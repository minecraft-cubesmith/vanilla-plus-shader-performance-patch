#!/usr/bin/env bash
# Adds Distant Horizons support and performance options to your own copy of Vanilla Plus
# Shader. For Linux and macOS. Works with bash 3.2 and any awk. Needs unzip.
# Unofficial; not affiliated with RRe36.

set -euo pipefail
export LC_ALL=C
# These would let the environment change what the standard tools do.
unset GZIP UNZIP UNZIPOPT POSIXLY_CORRECT CDPATH

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
data="$here/patch"
table="$data/patch.tsv"
tab=$'\t'

usage() {
    cat <<TEXT
Usage: bash patch.sh [--input] $original_name [options]

Without an input, $original_name is taken from the current folder or from the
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
TEXT
}

fail() {
    printf 'ERROR: %s\n' "$*" >&2
    exit 1
}

wrong_usage() {
    printf 'ERROR: %s (see --help)\n' "$*" >&2
    exit 2
}

sha256() {
    if command -v sha256sum >/dev/null; then
        sha256sum
    else
        shasum -a 256
    fi | cut -d ' ' -f 1
}

[ -f "$table" ] || fail "The folder 'patch' is missing. Extract the whole ZIP file of the release."
IFS=$tab read -r _ patcher_version shader_version archive_sha content_sha < "$table"
original_name="VanillaPlus_v$shader_version.zip"

# --- Arguments ---

input='' output='' mode=recommended skipped=' '
try_unknown=0 dry_run=0 overwrite=0 verbose=0
set_mode() {
    [ "$mode" = recommended ] || wrong_usage "--optimize and --neutral do not work together"
    mode=$1
}
while [ $# -gt 0 ]; do
    case $1 in
        --input | --output | --skip-optimization)
            [ $# -ge 2 ] || wrong_usage "$1 needs a value"
            case $1 in
                --input) input=$2 ;;
                --output) output=$2 ;;
                *)
                    cut -f 1,2 "$table" | grep -Fqx -- "optimization$tab$2" ||
                        wrong_usage "Unknown optimization: $2"
                    skipped="$skipped$2 "
                    ;;
            esac
            shift
            ;;
        --optimize) set_mode optimize ;;
        --neutral) set_mode neutral ;;
        --try-unknown-version) try_unknown=1 ;;
        --dry-run) dry_run=1 ;;
        --overwrite) overwrite=1 ;;
        --verbose) verbose=1 ;;
        --version)
            echo "vanilla-plus-dh-patcher $patcher_version"
            exit
            ;;
        --help | -h)
            usage
            exit
            ;;
        -*) wrong_usage "Unknown option: $1" ;;
        *)
            [ -z "$input" ] || wrong_usage "More than one input: $1"
            input=$1
            ;;
    esac
    shift
done
[ "$mode" != neutral ] || [ "$skipped" = ' ' ] ||
    wrong_usage "--skip-optimization does not work with --neutral"

if [ -z "$input" ]; then
    for folder in . "$here"; do
        if [ -f "$folder/$original_name" ]; then
            input="$folder/$original_name"
            break
        fi
    done
    [ -n "$input" ] || wrong_usage "Give the path of $original_name"
fi
[ -f "$input" ] || fail "Input file not found: $input"
[ -n "$output" ] || output="${input%.[zZ][iI][pP]} DH.zip"
# A leading dash would look like an option to the tools below.
case $input in -*) input="./$input" ;; esac
case $output in -*) output="./$output" ;; esac
[ ! "$output" -ef "$input" ] || fail "Input and output are the same file"
[ ! -d "$output" ] || fail "Output is a folder: $output"
output_folder=$(dirname "$output")
if [ $dry_run = 0 ]; then
    [ ! -e "$output" ] || [ $overwrite = 1 ] ||
        fail "Output already exists: $output (use --overwrite)"
    [ -d "$output_folder" ] || fail "Output folder does not exist: $output_folder"
fi
command -v unzip >/dev/null || fail "unzip is not installed"

# --- Extract and identify ---

work=$(mktemp -d "${TMPDIR:-/tmp}/vpdh.XXXXXX")
unfinished=''
trap 'rm -rf "${work:?}"; [ -z "$unfinished" ] || rm -f "$unfinished"' EXIT
trap 'exit 130' INT TERM
original="$work/original"
patched="$work/patched"
mkdir "$original"

input_sha=$(sha256 < "$input")
unzip -Z1 "$input" > "$work/names" 2>/dev/null || fail "Cannot read archive: $input"
if grep -Eq '^/|(^|/)\.\.?(/|$)|[\\:*?"<>|]|[^ -~]' "$work/names"; then
    fail "Unsafe path in archive"
fi
[ -z "$(tr 'A-Z' 'a-z' < "$work/names" | sort | uniq -d)" ] || fail "Duplicate path in archive"
# No password prompt, no questions.
unzip -qq -n -P '' "$input" -d "$original" < /dev/null > /dev/null 2>&1 ||
    fail "Cannot read archive: $input"
[ -z "$(find "$original" ! -type f ! -type d)" ] || fail "Symbolic link in archive"
chmod -R u+rwX "$original"

[ ! -e "$original/vpdh-manifest.json" ] && [ ! -e "$original/shaders/lib/vpdh" ] ||
    fail "This archive is already patched. Use the original download as input."
[ -f "$original/shaders/shaders.properties" ] ||
    fail "No shaders/shaders.properties at the top level: not a shader pack, or it was zipped inside an extra folder."

list_files() { (cd "$1" && find . -type f | sed 's|^\./||' | sort); }

list_files "$original" > "$work/original-files"
actual_sha=$(
    grep '^shaders/' "$work/original-files" | while IFS= read -r name; do
        printf '%s\0%s\n' "$name" "$(sha256 < "$original/$name")"
    done | sha256
)
if [ "$actual_sha" != "$content_sha" ]; then
    [ $try_unknown = 1 ] || fail "Unknown or modified shader. Supported Vanilla Plus version: $shader_version.
  Archive SHA-256: $input_sha
  Content SHA-256: $actual_sha"
    shader_version=unknown
    content_sha=$actual_sha
fi

# --- Apply the edits ---

# Every text goes through awk with an X at the end, so that a missing line break at the
# end of the file is kept.
insert_block() { # file payload identifier position comment anchor following path
    { cat "$1"; printf X; } |
        PAYLOAD=$2 ID=$3 POSITION=$4 COMMENT=$5 ANCHOR=$6 FOLLOWING=$7 NAME=$8 awk '
        { line[NR] = $0 }
        END {
            line[NR] = substr(line[NR], 1, length(line[NR]) - 1)
            position = ENVIRON["POSITION"]
            newline = "\n"
            for (i = 1; i < NR; i++) if (line[i] ~ /\r$/) newline = "\r\n"
            begin = (position == "end" ? "END-OF-FILE" : "BEGIN")
            block = ENVIRON["COMMENT"] " [VPDH:" begin " " ENVIRON["ID"] "]"
            while ((getline text < ENVIRON["PAYLOAD"]) > 0) block = block newline text
            block = block newline ENVIRON["COMMENT"] " [VPDH:END " ENVIRON["ID"] "]"

            target = 0
            if (position != "end") {
                anchor = ENVIRON["ANCHOR"]
                following = ENVIRON["FOLLOWING"]
                for (i = 1; i <= NR; i++) {
                    if (line[i] !~ anchor) continue
                    if (following != "-" && (i == NR || line[i + 1] !~ following)) continue
                    found++
                    target = i
                    if (position == "after") target += (following == "-" ? 1 : 2)
                }
                if (found != 1 || target > NR) {
                    printf "ERROR: %s: edit %s expected 1 match, found %d\n", ENVIRON["NAME"], ENVIRON["ID"], found > "/dev/stderr"
                    exit 1
                }
            }
            for (i = 1; i <= NR; i++) {
                if (i == target) printf "%s%s", block, newline
                printf "%s%s", line[i], (i < NR ? "\n" : "")
            }
            if (position == "end") printf "%s%s", newline, block
        }'
}

# Prints the one line of shaders.properties that begins with the key, joined if a
# backslash continues it.
property_line() { # key
    KEY="$1=" awk '
        { sub(/\r$/, "") }
        continued { sub(/^[ \t]+/, "") }
        { text = (continued ? text $0 : $0); continued = 0 }
        /\\$/ { text = substr(text, 1, length(text) - 1); continued = 1; next }
        index(text, ENVIRON["KEY"]) == 1 { found++; result = text }
        END { if (found != 1) exit 1; print result }
    ' "$original/shaders/shaders.properties" ||
        fail "shaders/shaders.properties: '$1' not found"
}

cp -R "$original" "$patched"
screen=$(property_line screen)
sliders=$(property_line sliders)
payload="$work/payload"
: > "$work/created"
: > "$work/changed"
: > "$work/summary-compatibility"
: > "$work/summary-performance"

while IFS=$tab read -r kind group path purpose file id position comment anchor following; do
    target="$patched/$path"
    case $kind in
        create)
            [ ! -e "$target" ] || fail "File to create already exists: $path"
            mkdir -p "$(dirname "$target")"
            cat "$data/payload/$file" > "$target"
            echo "$path" >> "$work/created"
            verb=create
            ;;
        insert)
            [ -f "$target" ] || fail "File to modify is missing: $path"
            SCREEN=$screen SLIDERS=$sliders awk '
                index($0, "screen=@SCREEN@") == 1 { $0 = ENVIRON["SCREEN"] substr($0, 16) }
                index($0, "sliders=@SLIDERS@") == 1 { $0 = ENVIRON["SLIDERS"] substr($0, 18) }
                { print }
            ' "$data/payload/$file" > "$payload"
            insert_block "$target" "$payload" "$id" "$position" "$comment" "$anchor" \
                "$following" "$path" > "$work/new"
            cat "$work/new" > "$target"
            echo "$path" >> "$work/changed"
            verb=modify
            ;;
        *) continue ;;
    esac
    [ $verbose = 0 ] || echo "Applied $path: $purpose" >&2
    echo "  [$verb] $path: $purpose" >> "$work/summary-$group"
done < "$table"

# --- Defaults of the options ---

set_option() { # name value
    local module count=0
    for module in "$patched"/shaders/lib/vpdh/*.glsl; do
        grep -Eq "^(//)?#define $1( |\$)" "$module" || continue
        count=$((count + 1))
        NAME=$1 VALUE=$2 awk '
            BEGIN { name = ENVIRON["NAME"]; value = ENVIRON["VALUE"] }
            value == "on" && $0 == "//#define " name { print "#define " name; next }
            value != "on" && index($0, "#define " name " ") == 1 {
                rest = substr($0, length("#define " name " ") + 1)
                sub(/^[^ \t]+/, "", rest)
                print "#define " name " " value rest
                next
            }
            { print }
        ' "$module" > "$work/new"
        cat "$work/new" > "$module"
    done
    [ $count = 1 ] || fail "Option $1 was found $count times"
}

enabled=''
: > "$work/enabled"
if [ "$mode" != neutral ]; then
    while IFS=$tab read -r kind id option summary; do
        [ "$kind" = optimization ] || continue
        case $skipped in *" $id "*) continue ;; esac
        set_option "$option" on
        enabled="$enabled${enabled:+,}
    \"$id\""
        echo "    $id: $summary" >> "$work/enabled"
    done < "$table"
fi
if [ "$mode" = recommended ]; then
    while IFS=$tab read -r kind option value; do
        [ "$kind" != option ] || set_option "$option" "$value"
    done < "$table"
fi

# --- Verify: without the marked blocks, every original file has to be unchanged ---

strip_blocks() {
    { cat "$1"; printf X; } | awk '
        function flush() {
            if (held) printf "%s%s", (printed++ ? "\n" : ""), previous
            held = 0
        }
        inside {
            if (index($0, "[VPDH:END " id "]")) {
                inside = 0
                # The text ends right after the last block of this kind.
                if (at_end && $0 ~ /X$/) finished = 1
            }
            next
        }
        match($0, /\[VPDH:(BEGIN|END-OF-FILE) [A-Za-z0-9_-]+\]/) {
            id = substr($0, RSTART, RLENGTH - 1)
            sub(/^[^ ]* /, "", id)
            at_end = index($0, "[VPDH:END-OF-FILE ") > 0
            # The line break before such a block belongs to it.
            if (at_end) sub(/\r$/, "", previous)
            inside = 1
            next
        }
        { flush(); previous = $0; held = 1 }
        END {
            if (inside) exit 1
            if (!finished) previous = substr(previous, 1, length(previous) - 1)
            flush()
        }'
}

list_files "$patched" > "$work/patched-files"
sort "$work/original-files" "$work/created" | cmp -s - "$work/patched-files" ||
    fail "Unexpected or missing files after patching"
while IFS= read -r path; do
    if grep -Fqx -- "$path" "$work/changed"; then
        strip_blocks "$patched/$path" | cmp -s - "$original/$path" ||
            fail "$path: differs from the original outside marked blocks"
    else
        cmp -s "$patched/$path" "$original/$path" ||
            fail "$path: changed although no edit targets it"
    fi
done < "$work/original-files"

cat > "$patched/vpdh-manifest.json" <<TEXT
{
  "notice": "Private, locally modified copy of Vanilla Plus Shader by RRe36 (All Rights Reserved). Do not redistribute.",
  "patcher": "vanilla-plus-dh-patcher",
  "patcher_version": "$patcher_version",
  "shader_version": "$shader_version",
  "source_content_sha256": "$content_sha",
  "optimizations": [$enabled${enabled:+
  }]
}
TEXT

# --- Pack ---

# A ZIP archive without compression is simple enough to write here. The result does not
# depend on the system, and the program zip is not needed.
bytes() { # number of bytes, value; sets $escaped, least significant byte first
    local i value=$2 part
    escaped=''
    for ((i = 0; i < $1; i++)); do
        printf -v part '\\x%02x' $((value & 255))
        escaped="$escaped$part"
        value=$((value >> 8))
    done
}

write_archive() { # folder
    local name size crc common offset=0 count=0 directory_size escaped
    : > "$work/directory"
    list_files "$1" > "$work/output-files"
    while IFS= read -r name; do
        size=$(($(wc -c < "$1/$name")))
        # The last eight bytes of gzip data are the CRC and the size.
        crc=$(gzip -c < "$1/$name" | tail -c 8 | od -An -tx1 | tr -d '\n' |
            awk '{ printf "\\x%s\\x%s\\x%s\\x%s", $1, $2, $3, $4 }')
        # No flags, stored, 1980-01-01 00:00, CRC, both sizes, length of the name
        common="\\x14\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x21\\x00$crc"
        bytes 4 "$size"
        common="$common$escaped$escaped"
        bytes 2 ${#name}
        common="$common$escaped\\x00\\x00"
        bytes 4 $offset
        printf "PK\\x03\\x04$common"
        printf '%s' "$name"
        cat "$1/$name"
        {
            # A regular file with the permissions 644
            printf "PK\\x01\\x02\\x14\\x03$common\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\x00\\xa4\\x81$escaped"
            printf '%s' "$name"
        } >> "$work/directory"
        offset=$((offset + 30 + ${#name} + size))
        count=$((count + 1))
    done < "$work/output-files"
    directory_size=$(($(wc -c < "$work/directory")))
    cat "$work/directory"
    bytes 2 $count
    common="$escaped$escaped"
    bytes 4 $directory_size
    common="$common$escaped"
    bytes 4 $offset
    printf "PK\\x05\\x06\\x00\\x00\\x00\\x00$common$escaped\\x00\\x00"
}

settings_note=''
if [ $dry_run = 0 ]; then
    unfinished=$(mktemp "$output_folder/.vpdh-XXXXXX") || fail "Cannot write to $output_folder"
    write_archive "$patched" > "$unfinished"
    unzip -tqq "$unfinished" > /dev/null || fail "The new archive is damaged"
    chmod 644 "$unfinished"
    [ ! -e "$output" ] || [ $overwrite = 1 ] ||
        fail "Output already exists: $output (use --overwrite)"
    mv -f "$unfinished" "$output"
    unfinished=''
    if [ "$mode" = recommended ]; then
        # Iris keeps the choices of the player in this file, so never replace it.
        if [ -e "$output.txt" ]; then
            settings_note='Kept your existing settings file of this archive.'
        else
            cat "$data/settings.txt" > "$output.txt"
            settings_note="Settings (keep next to it): $output.txt"
        fi
    fi
fi
[ "$(sha256 < "$input")" = "$input_sha" ] ||
    fail "The input archive changed while it was being patched"

# --- Summary ---

origin='repacked, same content'
[ "$input_sha" != "$archive_sha" ] || origin='official archive'
[ "$shader_version" != unknown ] || origin='not supported yet'
count_lines() { echo $(($(wc -l < "$1"))); }
echo "Vanilla Plus Shader $shader_version ($origin)"
echo
echo "Distant Horizons compatibility ($(count_lines "$work/summary-compatibility") edits):"
cat "$work/summary-compatibility"
echo
echo "Performance options ($(count_lines "$work/summary-performance") edits):"
cat "$work/summary-performance"
if [ -s "$work/enabled" ]; then
    echo "  Switched on by default:"
    cat "$work/enabled"
else
    echo "  All optimizations are switched off by default."
fi
[ "$mode" != recommended ] ||
    echo "  Upscaling, clouds, reflections, LOD light: recommended values."
echo "  Change them in the game: shader settings > Performance."
echo
echo "All edits verified; the rest of the shader is unchanged."
if [ $dry_run = 1 ]; then
    echo "Dry run: nothing was written."
else
    echo "Created: $output"
    echo "SHA-256: $(sha256 < "$output")"
    [ -z "$settings_note" ] || echo "$settings_note"
    echo "For personal use only. Do not share the generated archive."
fi
