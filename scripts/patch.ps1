# Adds Distant Horizons support and performance options to your own copy of Vanilla Plus
# Shader. For Windows PowerShell 5.1 and PowerShell 7. Start it with patch.cmd.
# Unofficial; not affiliated with RRe36.

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

# ORIGINAL stands for the name of the supported archive.
$usage = @'
Usage: patch.cmd [--input] ORIGINAL [options]

Without an input, ORIGINAL is taken from the current folder or from the
folder of this script. It is never modified.

  --output ZIP              archive to create (default: "<input> DH.zip")
  --optimize                start only with the optimizations that keep the image unchanged
  --neutral                 start with every option switched off, like the original
  --skip-optimization NAME  leave one optimization switched off; repeatable
  --try-unknown-version     try the patch on a shader version that is not supported yet
  --dry-run                 run every step and check, but write nothing
  --overwrite               replace the output if it exists
  --verbose                 list every step
  --version                 print the version of the patcher
  --help                    print this text
'@

$utf8 = New-Object System.Text.UTF8Encoding($false, $true)
$ordinal = [StringComparer]::Ordinal

function Stop-Patch([string] $message, [int] $code = 1) {
    $failure = New-Object System.Exception($message)
    $failure.Data['code'] = $code
    throw $failure
}

function Stop-Usage([string] $message) {
    Stop-Patch "$message (see --help)" 2
}

function Get-Sha256([byte[]] $bytes) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $hash = $sha.ComputeHash($bytes) } finally { $sha.Dispose() }
    return [BitConverter]::ToString($hash).Replace('-', '').ToLowerInvariant()
}

function Get-FullPath([string] $path) {
    # .NET has its own current folder, which is not the one of PowerShell.
    return $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($path)
}

function Get-SortedNames($files) {
    $names = [string[]] @($files.Keys)
    [Array]::Sort($names, $ordinal)
    return , $names
}

function Test-SameBytes([byte[]] $first, [byte[]] $second) {
    return $first.Length -eq $second.Length -and
        [Convert]::ToBase64String($first) -ceq [Convert]::ToBase64String($second)
}

# Returns the files of an archive as a table from names to bytes.
function Read-Archive([byte[]] $bytes, [string] $path) {
    $files = New-Object 'Collections.Generic.Dictionary[string,byte[]]' $ordinal
    $seen = New-Object 'Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    $stream = New-Object IO.MemoryStream(, $bytes)
    try {
        $archive = New-Object IO.Compression.ZipArchive($stream)
        foreach ($entry in $archive.Entries) {
            $name = $entry.FullName
            if ($name -match '^/|(^|/)\.\.?(/|$)|[\\:*?"<>|]|[^ -~]') {
                Stop-Patch 'Unsafe path in archive'
            }
            if (-not $seen.Add($name)) { Stop-Patch 'Duplicate path in archive' }
            if ($name.EndsWith('/')) { continue }
            $content = New-Object IO.MemoryStream
            $source = $entry.Open()
            try { $source.CopyTo($content) } finally { $source.Dispose() }
            $files[$name] = $content.ToArray()
        }
    } catch {
        if ($_.Exception.Data.Contains('code')) { throw }
        Stop-Patch "Cannot read archive: $path"
    }
    return , $files
}

function Get-Crc([byte[]] $bytes) {
    if ($bytes.Length -eq 0) { return [uint32] 0 }
    # The last eight bytes of gzip data are the CRC and the size.
    $target = New-Object IO.MemoryStream
    $gzip = New-Object IO.Compression.GZipStream($target, [IO.Compression.CompressionMode]::Compress)
    $gzip.Write($bytes, 0, $bytes.Length)
    $gzip.Dispose()
    $data = $target.ToArray()
    return [BitConverter]::ToUInt32($data, $data.Length - 8)
}

# A ZIP archive without compression is simple enough to write here. The result does not
# depend on the system.
function Write-Archive($files) {
    $stream = New-Object IO.MemoryStream
    $writer = New-Object IO.BinaryWriter($stream)
    $directory = New-Object IO.MemoryStream
    $entries = New-Object IO.BinaryWriter($directory)
    foreach ($name in (Get-SortedNames $files)) {
        $bytes = $files[$name]
        $encoded = $utf8.GetBytes($name)
        $offset = [uint32] $stream.Position
        $common = New-Object IO.MemoryStream
        $header = New-Object IO.BinaryWriter($common)
        # Version, no flags, stored, 1980-01-01 00:00
        foreach ($value in 20, 0, 0, 0, 0x21) { $header.Write([uint16] $value) }
        $header.Write([uint32] (Get-Crc $bytes))
        $header.Write([uint32] $bytes.Length)
        $header.Write([uint32] $bytes.Length)
        $header.Write([uint16] $encoded.Length)
        $header.Write([uint16] 0)
        $writer.Write([uint32] 0x04034b50)
        $writer.Write($common.ToArray())
        $writer.Write($encoded)
        $writer.Write($bytes)
        $entries.Write([uint32] 0x02014b50)
        $entries.Write([uint16] 0x0314)
        $entries.Write($common.ToArray())
        foreach ($value in 0, 0, 0) { $entries.Write([uint16] $value) }
        # A regular file with the permissions 644
        $entries.Write([uint32] 2175008768)
        $entries.Write($offset)
        $entries.Write($encoded)
    }
    $start = [uint32] $stream.Position
    $writer.Write($directory.ToArray())
    $writer.Write([uint32] 0x06054b50)
    foreach ($value in 0, 0, $files.Count, $files.Count) { $writer.Write([uint16] $value) }
    $writer.Write([uint32] $directory.Length)
    $writer.Write($start)
    $writer.Write([uint16] 0)
    return , $stream.ToArray()
}

function Add-Block([string] $text, $edit, [string] $payload) {
    $newline = "`n"
    if ($text.Contains("`r`n")) { $newline = "`r`n" }
    $begin = 'BEGIN'
    if ($edit.Position -eq 'end') { $begin = 'END-OF-FILE' }
    $lines = @("$($edit.Comment) [VPDH:$begin $($edit.Id)]") + $payload.TrimEnd("`n").Split("`n") +
        @("$($edit.Comment) [VPDH:END $($edit.Id)]")
    $block = $lines -join $newline
    if ($edit.Position -eq 'end') { return $text + $newline + $block }

    $pattern = $edit.Anchor
    if ($edit.Following -ne '-') {
        $pattern = "$pattern[^\n]*\n" + $edit.Following.Substring(1)
    }
    $found = [regex]::Matches($text, $pattern, 'Multiline, CultureInvariant')
    if ($found.Count -ne 1) {
        Stop-Patch "$($edit.Path): edit $($edit.Id) expected 1 match, found $($found.Count)"
    }
    if ($edit.Position -eq 'before') {
        $index = $found[0].Index
    } else {
        $index = $text.IndexOf("`n", $found[0].Index + $found[0].Length) + 1
        if ($index -eq 0) { Stop-Patch "$($edit.Path): no line after $($edit.Id)" }
    }
    return $text.Substring(0, $index) + $block + $newline + $text.Substring($index)
}

function Remove-Blocks([string] $text) {
    $text = [regex]::Replace(
        $text,
        '\r?\n[^\n]*\[VPDH:END-OF-FILE ([\w-]+)\]\r?\n.*?\[VPDH:END \1\]',
        '', 'Singleline')
    return [regex]::Replace(
        $text,
        '^[^\n]*\[VPDH:BEGIN ([\w-]+)\]\r?\n.*?^[^\n]*\[VPDH:END \1\]\r?\n',
        '', 'Singleline, Multiline')
}

# Returns the one line of shaders.properties that begins with the key.
function Get-PropertyLine([string] $properties, [string] $key) {
    $joined = [regex]::Replace($properties.Replace("`r`n", "`n"), '\\\n[ \t]*', '')
    $found = [regex]::Matches($joined, "^$key=[^\n]*", 'Multiline')
    if ($found.Count -ne 1) { Stop-Patch "shaders/shaders.properties: '$key' not found" }
    return $found[0].Value
}

function Set-Option($files, [string] $name, [string] $value) {
    $count = 0
    foreach ($path in (Get-SortedNames $files)) {
        if ($path -cnotmatch '^shaders/lib/vpdh/[^/]*\.glsl$') { continue }
        $text = $utf8.GetString($files[$path])
        $found = [regex]::Matches($text, "^(//)?#define $name( [^\n]*)?$", 'Multiline')
        if ($found.Count -eq 0) { continue }
        $count += $found.Count
        $rest = $found[0].Groups[2].Value
        $line = "#define $name"
        if ($value -ne 'on') { $line += " $value" + [regex]::Replace($rest, '^ [^ \t]+', '') }
        $text = $text.Substring(0, $found[0].Index) + $line +
            $text.Substring($found[0].Index + $found[0].Length)
        $files[$path] = $utf8.GetBytes($text)
    }
    if ($count -ne 1) { Stop-Patch "Option $name was found $count times" }
}

function Invoke-Patch([string[]] $arguments) {
    $data = Join-Path $PSScriptRoot 'patch'
    $table = Join-Path $data 'patch.tsv'
    if (-not (Test-Path -LiteralPath $table)) {
        Stop-Patch "The folder 'patch' is missing. Extract the whole ZIP file of the release first."
    }
    $rows = @([IO.File]::ReadAllText($table, $utf8).TrimEnd("`n").Split("`n") |
        ForEach-Object { , $_.Split("`t") })
    $null, $patcherVersion, $shaderVersion, $archiveSha, $contentSha = $rows[0]
    $originalName = "VanillaPlus_v$shaderVersion.zip"
    $optimizations = @($rows | Where-Object { $_[0] -eq 'optimization' })

    # --- Arguments ---

    $inputPath = ''
    $output = ''
    $mode = 'recommended'
    $skipped = @()
    $flags = @{}
    for ($i = 0; $i -lt $arguments.Length; $i++) {
        $argument = $arguments[$i]
        if ('--input', '--output', '--skip-optimization' -ccontains $argument) {
            $i++
            if ($i -ge $arguments.Length) { Stop-Usage "$argument needs a value" }
            $value = $arguments[$i]
            if ($argument -eq '--input') {
                $inputPath = $value
            } elseif ($argument -eq '--output') {
                $output = $value
            } else {
                if (@($optimizations | Where-Object { $_[1] -ceq $value }).Count -eq 0) {
                    Stop-Usage "Unknown optimization: $value"
                }
                $skipped += $value
            }
        } elseif ('--optimize', '--neutral' -ccontains $argument) {
            if ($mode -ne 'recommended') {
                Stop-Usage '--optimize and --neutral do not work together'
            }
            $mode = $argument.Substring(2)
        } elseif ('--try-unknown-version', '--dry-run', '--overwrite', '--verbose' -ccontains $argument) {
            $flags[$argument] = $true
        } elseif ($argument -ceq '--version') {
            Write-Output "vanilla-plus-dh-patcher $patcherVersion"
            return
        } elseif ('--help', '-h', '/?' -ccontains $argument) {
            Write-Output $usage.Replace('ORIGINAL', $originalName)
            return
        } elseif ($argument.StartsWith('-')) {
            Stop-Usage "Unknown option: $argument"
        } elseif ($inputPath) {
            Stop-Usage "More than one input: $argument"
        } else {
            $inputPath = $argument
        }
    }
    if ($mode -eq 'neutral' -and $skipped.Count) {
        Stop-Usage '--skip-optimization does not work with --neutral'
    }
    $dryRun = $flags.ContainsKey('--dry-run')
    $overwrite = $flags.ContainsKey('--overwrite')

    if (-not $inputPath) {
        foreach ($folder in (Get-FullPath '.'), $PSScriptRoot) {
            $candidate = Join-Path $folder $originalName
            if (Test-Path -LiteralPath $candidate) { $inputPath = $candidate; break }
        }
        if (-not $inputPath) { Stop-Usage "Give the path of $originalName" }
    }
    $inputPath = Get-FullPath $inputPath
    if (-not (Test-Path -LiteralPath $inputPath -PathType Leaf)) {
        Stop-Patch "Input file not found: $inputPath"
    }
    if (-not $output) { $output = ($inputPath -replace '\.zip$', '') + ' DH.zip' }
    $output = Get-FullPath $output
    if ($output -eq $inputPath) { Stop-Patch 'Input and output are the same file' }
    if (Test-Path -LiteralPath $output -PathType Container) { Stop-Patch "Output is a folder: $output" }
    if (-not $dryRun) {
        if ((Test-Path -LiteralPath $output) -and -not $overwrite) {
            Stop-Patch "Output already exists: $output (use --overwrite)"
        }
        $folder = [IO.Path]::GetDirectoryName($output)
        if (-not (Test-Path -LiteralPath $folder)) { Stop-Patch "Output folder does not exist: $folder" }
    }

    # --- Read and identify ---

    $inputBytes = [IO.File]::ReadAllBytes($inputPath)
    $inputSha = Get-Sha256 $inputBytes
    $original = Read-Archive $inputBytes $inputPath
    $names = Get-SortedNames $original
    if (@($names -clike 'shaders/lib/vpdh/*').Count -or $original.ContainsKey('vpdh-manifest.json')) {
        Stop-Patch 'This archive is already patched. Use the original download as input.'
    }
    if (-not $original.ContainsKey('shaders/shaders.properties')) {
        Stop-Patch ('No shaders/shaders.properties at the top level: not a shader pack, ' +
            'or it was zipped inside an extra folder.')
    }
    $list = New-Object Text.StringBuilder
    foreach ($name in $names) {
        if ($name.StartsWith('shaders/', [StringComparison]::Ordinal)) {
            [void] $list.Append("$name`0$(Get-Sha256 $original[$name])`n")
        }
    }
    $actualSha = Get-Sha256 $utf8.GetBytes($list.ToString())
    if ($actualSha -ne $contentSha) {
        if (-not $flags.ContainsKey('--try-unknown-version')) {
            Stop-Patch ("Unknown or modified shader. Supported Vanilla Plus version: $shaderVersion." +
                "`n  Archive SHA-256: $inputSha`n  Content SHA-256: $actualSha")
        }
        $shaderVersion = 'unknown'
        $contentSha = $actualSha
    }

    # --- Apply the edits ---

    $properties = $utf8.GetString($original['shaders/shaders.properties'])
    $screen = Get-PropertyLine $properties 'screen'
    $sliders = Get-PropertyLine $properties 'sliders'
    $patched = New-Object 'Collections.Generic.Dictionary[string,byte[]]' $original, $ordinal
    $created = New-Object 'Collections.Generic.HashSet[string]' $ordinal
    $changed = New-Object 'Collections.Generic.HashSet[string]' $ordinal
    $summary = @{ compatibility = @(); performance = @() }
    foreach ($row in $rows) {
        if ('create', 'insert' -cnotcontains $row[0]) { continue }
        $kind, $group, $path, $purpose, $file = $row[0..4]
        $payload = [IO.File]::ReadAllBytes((Join-Path (Join-Path $data 'payload') $file))
        if ($kind -eq 'create') {
            if ($patched.ContainsKey($path)) { Stop-Patch "File to create already exists: $path" }
            $patched[$path] = $payload
            [void] $created.Add($path)
            $verb = 'create'
        } else {
            if (-not $patched.ContainsKey($path)) { Stop-Patch "File to modify is missing: $path" }
            $edit = @{
                Path = $path; Id = $row[5]; Position = $row[6]; Comment = $row[7]
                Anchor = $row[8]; Following = $row[9]
            }
            $text = $utf8.GetString($payload)
            $text = $text.Replace('screen=@SCREEN@', $screen).Replace('sliders=@SLIDERS@', $sliders)
            $patched[$path] = $utf8.GetBytes((Add-Block $utf8.GetString($patched[$path]) $edit $text))
            [void] $changed.Add($path)
            $verb = 'modify'
        }
        if ($flags.ContainsKey('--verbose')) { [Console]::Error.WriteLine("Applied ${path}: $purpose") }
        $summary[$group] += "  [$verb] ${path}: $purpose"
    }

    # --- Defaults of the options ---

    $enabled = @()
    if ($mode -ne 'neutral') {
        $enabled = @($optimizations | Where-Object { $skipped -cnotcontains $_[1] })
        foreach ($row in $enabled) { Set-Option $patched $row[2] 'on' }
    }
    if ($mode -eq 'recommended') {
        foreach ($row in $rows) {
            if ($row[0] -eq 'option') { Set-Option $patched $row[1] $row[2] }
        }
    }

    # --- Verify: without the marked blocks, every original file has to be unchanged ---

    if ($patched.Count -ne $original.Count + $created.Count) {
        Stop-Patch 'Unexpected or missing files after patching'
    }
    foreach ($name in $names) {
        $result = $patched[$name]
        if ($changed.Contains($name)) {
            $result = $utf8.GetBytes((Remove-Blocks $utf8.GetString($result)))
        }
        if (-not (Test-SameBytes $result $original[$name])) {
            Stop-Patch "${name}: differs from the original outside marked blocks"
        }
    }

    $identifiers = '[]'
    if ($enabled.Count) {
        $quoted = @($enabled | ForEach-Object { "    `"$($_[1])`"" })
        $identifiers = "[`n" + ($quoted -join ",`n") + "`n  ]"
    }
    $manifest = @(
        '{'
        '  "notice": "Private, locally modified copy of Vanilla Plus Shader by RRe36 (All Rights Reserved). Do not redistribute.",'
        '  "patcher": "vanilla-plus-dh-patcher",'
        "  `"patcher_version`": `"$patcherVersion`","
        "  `"shader_version`": `"$shaderVersion`","
        "  `"source_content_sha256`": `"$contentSha`","
        "  `"optimizations`": $identifiers"
        '}'
        ''
    )
    $patched['vpdh-manifest.json'] = $utf8.GetBytes($manifest -join "`n")

    # --- Pack ---

    $settingsNote = ''
    if (-not $dryRun) {
        $bytes = Write-Archive $patched
        # A file next to the output, so that a problem never leaves a half-written archive.
        $unfinished = Join-Path $folder ('.vpdh-' + [Guid]::NewGuid().ToString('N'))
        try {
            [IO.File]::WriteAllBytes($unfinished, $bytes)
            if ($overwrite -and (Test-Path -LiteralPath $output)) { [IO.File]::Delete($output) }
            [IO.File]::Move($unfinished, $output)
        } catch {
            Stop-Patch "Cannot write ${output}: $($_.Exception.Message)"
        } finally {
            [IO.File]::Delete($unfinished)
        }
        if ($mode -eq 'recommended') {
            # Iris keeps the choices of the player in this file, so never replace it.
            if (Test-Path -LiteralPath "$output.txt") {
                $settingsNote = 'Kept your existing settings file of this archive.'
            } else {
                [IO.File]::Copy((Join-Path $data 'settings.txt'), "$output.txt")
                $settingsNote = "Settings (keep next to it): $output.txt"
            }
        }
    }
    if ((Get-Sha256 ([IO.File]::ReadAllBytes($inputPath))) -ne $inputSha) {
        Stop-Patch 'The input archive changed while it was being patched'
    }

    # --- Summary ---

    $origin = 'repacked, same content'
    if ($inputSha -eq $archiveSha) { $origin = 'official archive' }
    if ($shaderVersion -eq 'unknown') { $origin = 'not supported yet' }
    Write-Output "Vanilla Plus Shader $shaderVersion ($origin)", ''
    Write-Output "Distant Horizons compatibility ($($summary.compatibility.Count) edits):"
    Write-Output $summary.compatibility, ''
    Write-Output "Performance options ($($summary.performance.Count) edits):" $summary.performance
    if ($enabled.Count) {
        Write-Output '  Switched on by default:'
        Write-Output @($enabled | ForEach-Object { "    $($_[1]): $($_[3])" })
    } else {
        Write-Output '  All optimizations are switched off by default.'
    }
    if ($mode -eq 'recommended') {
        Write-Output '  Upscaling, clouds, reflections, LOD light: recommended values.'
    }
    Write-Output '  Change them in the game: shader settings > Performance.', ''
    Write-Output 'All edits verified; the rest of the shader is unchanged.'
    if ($dryRun) {
        Write-Output 'Dry run: nothing was written.'
    } else {
        Write-Output "Created: $output" "SHA-256: $(Get-Sha256 $bytes)"
        if ($settingsNote) { Write-Output $settingsNote }
        Write-Output 'For personal use only. Do not share the generated archive.'
    }
}

try {
    Invoke-Patch ([string[]] $args)
} catch {
    [Console]::Error.WriteLine("ERROR: $($_.Exception.Message)")
    if ($_.Exception.Data.Contains('code')) { exit $_.Exception.Data['code'] }
    exit 1
}
exit 0
