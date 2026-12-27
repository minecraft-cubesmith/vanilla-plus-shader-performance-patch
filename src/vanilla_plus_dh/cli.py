"""Command-line interface."""

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from vanilla_plus_dh import __version__
from vanilla_plus_dh.edits import Edit, NewFile
from vanilla_plus_dh.errors import PatcherError
from vanilla_plus_dh.patcher import PatchRequest, PatchResult, run
from vanilla_plus_dh.patches import VERSION_PATCHES

LOGGER: logging.Logger = logging.getLogger(name=__name__)


def _optimization_names() -> list[str]:
    """List the identifiers of all optimizations.

    Returns:
        Sorted, unique identifiers.
    """
    return sorted(
        {
            optimization.identifier
            for patch in VERSION_PATCHES
            for optimization in patch.optimizations
        }
    )


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser.

    Returns:
        The configured parser.
    """
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="vanilla_plus_dh",
        description=(
            "Add Distant Horizons support to your own copy of Vanilla Plus Shader. "
            "Unofficial; not affiliated with RRe36."
        ),
    )
    parser.add_argument(
        "--input",
        required=True,
        type=Path,
        metavar="ZIP",
        help="original Vanilla Plus archive (never modified)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        metavar="ZIP",
        help='archive to create (default: "<input> DH.zip" next to the input)',
    )
    defaults: argparse._MutuallyExclusiveGroup = parser.add_mutually_exclusive_group()
    defaults.add_argument(
        "--optimize",
        action="store_true",
        help=(
            "start only with the optimizations that keep the image unchanged, "
            "not with the recommended settings"
        ),
    )
    defaults.add_argument(
        "--neutral",
        action="store_true",
        help="start with every option switched off, like the original shader",
    )
    parser.add_argument(
        "--skip-optimization",
        action="append",
        default=[],
        choices=_optimization_names(),
        metavar="NAME",
        help=(
            "leave one optimization switched off; repeatable "
            f"({', '.join(_optimization_names())})"
        ),
    )
    parser.add_argument(
        "--try-unknown-version",
        action="store_true",
        help="try the newest patch on a shader version that is not supported yet",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="run every step and check, but write nothing",
    )
    parser.add_argument(
        "--overwrite", action="store_true", help="replace the output if it exists"
    )
    parser.add_argument(
        "--show-diff",
        action="store_true",
        help="print a diff (quotes the original shader: do not publish it)",
    )
    parser.add_argument(
        "--verbose", action="store_true", help="log every step to standard error"
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    return parser


def _format_edits(edits: Sequence[Edit]) -> list[str]:
    """Format edits for the summary.

    Args:
        edits: Edits to list.

    Returns:
        One line per edit.
    """
    return [
        f"  [{'create' if isinstance(edit, NewFile) else 'modify'}] "
        f"{edit.path}: {edit.purpose}"
        for edit in edits
    ]


def format_summary(request: PatchRequest, result: PatchResult) -> str:
    """Describe a finished run.

    Args:
        request: What the user asked for.
        result: What was done.

    Returns:
        Text for standard output.
    """
    origin: str = (
        "official archive" if result.official_archive else "repacked, same content"
    )
    lines: list[str] = [
        f"Vanilla Plus Shader {result.version} ({origin})",
        "",
        f"Distant Horizons compatibility ({len(result.compatibility_edits)} edits):",
        *_format_edits(edits=result.compatibility_edits),
        "",
    ]
    lines.append(f"Performance options ({len(result.performance_edits)} edits):")
    lines.extend(_format_edits(edits=result.performance_edits))
    if result.optimizations:
        lines.append("  Switched on by default:")
        lines.extend(
            f"    {item.identifier}: {item.summary}" for item in result.optimizations
        )
    else:
        lines.append("  All switched off by default (--neutral).")
    if request.recommended:
        lines.append("  Upscaling, clouds, reflections, LOD light: recommended values.")
    lines.append("  Change them in the game: shader settings > Performance.")
    lines.extend(("", "All edits verified; the rest of the shader is unchanged."))

    if result.output_sha256 is None:
        lines.append("Dry run: nothing was written.")
    else:
        lines.append(f"Created: {request.output}")
        lines.append(f"SHA-256: {result.output_sha256}")
        if result.settings_path is not None:
            lines.append(f"Settings (keep next to it): {result.settings_path}")
        elif request.recommended:
            lines.append("Kept your existing settings file of this archive.")
        lines.append("For personal use only. Do not share the generated archive.")
    return "\n".join(lines)


def main(arguments: Sequence[str] | None = None) -> int:
    """Run the command-line interface.

    Args:
        arguments: Arguments without the program name, or None to use ``sys.argv``.

    Returns:
        Exit code: 0 on success, 1 on an expected failure.
    """
    parser: argparse.ArgumentParser = build_parser()
    options: argparse.Namespace = parser.parse_args(args=arguments)
    if options.skip_optimization and options.neutral:
        parser.error(message="--skip-optimization does not work with --neutral")

    logging.basicConfig(
        level=logging.DEBUG if options.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
        stream=sys.stderr,
    )

    source: Path = options.input
    request: PatchRequest = PatchRequest(
        source=source,
        output=options.output or source.with_name(f"{source.stem} DH.zip"),
        optimize=not options.neutral,
        recommended=not (options.neutral or options.optimize),
        try_unknown=options.try_unknown_version,
        skipped_optimizations=frozenset(options.skip_optimization),
        dry_run=options.dry_run,
        overwrite=options.overwrite,
        with_diff=options.show_diff,
    )

    try:
        result: PatchResult = run(request=request)
    except PatcherError as error:
        LOGGER.error("%s", error)
        return 1

    if result.diff:
        print(result.diff, end="\n\n")
    print(format_summary(request=request, result=result))
    return 0
