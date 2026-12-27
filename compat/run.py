"""Find untested versions, check them and write the table of the README.

Usage:
    python compat/run.py check --release 1.1.1 --artifact FILE   test new versions
    python compat/run.py table                                   only write the README

`compatibility.json` is the source of the table. A combination is added to it only if
`check.py` accepts it.
"""

import argparse
import datetime
import json
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "compatibility.json"
README = ROOT / "README.md"
BEGIN = "<!-- compatibility:begin (written by compat/run.py) -->"
END = "<!-- compatibility:end -->"
MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
MODRINTH = "https://api.modrinth.com/v2"
AGENT = "minecraft-compatibility-check/1.0"


def read_url(url):
    """Download a file, with two more attempts if the server has a problem."""
    for attempt in range(3):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.read()
        except OSError as error:
            if getattr(error, "code", 500) in (400, 401, 403, 404) or attempt == 2:
                raise
    raise AssertionError


def read_json(url):
    return json.loads(read_url(url))


def minecraft_releases():
    """Return all releases of Minecraft, oldest first."""
    versions = read_json(MANIFEST)["versions"]
    return [v["id"] for v in reversed(versions) if v["type"] == "release"]


def project_versions(slug, minecraft=None, loader=None):
    """Return the versions of a Modrinth project, newest first."""
    query = {}
    if minecraft:
        query["game_versions"] = json.dumps([minecraft])
    if loader:
        query["loaders"] = json.dumps([loader])
    url = f"{MODRINTH}/project/{slug}/version?{urllib.parse.urlencode(query)}"
    return sorted(read_json(url), key=lambda v: v["date_published"], reverse=True)


def short_version(version):
    """Reduce names such as "mc26.4-0.9.4-fabric" to the version of the mod."""
    text = version["version_number"]
    for game in sorted(version["game_versions"], key=len, reverse=True):
        text = re.sub(rf"(?<![\d.])(mc)?{re.escape(game)}(?![\d.])", " ", text)
    found = re.search(r"\d+(\.\d+)+(-?(alpha|beta|rc|a|b)[.\d]*)?", text)
    return found.group(0) if found else version["version_number"]


def newest_stable(versions):
    """Return the newest version that is not a beta, or None."""
    return next((v for v in versions if v["version_type"] == "release"), None)


def order(version):
    return [int(number) for number in re.findall(r"\d+", version)]


def group_minecraft(names, releases):
    """Write 26.4.X if every release that begins with 26.4 is in the list."""
    names = set(names)
    result = []
    for line in sorted({".".join(n.split(".")[:2]) for n in names}, key=order):
        known = {r for r in releases if r == line or r.startswith(line + ".")}
        found = {n for n in names if n == line or n.startswith(line + ".")}
        if len(known) > 1 and known <= found:
            result.append(line + ".X")
        else:
            result.extend(sorted(found, key=order))
    return result


def make_table(state, releases):
    """Return the rows. Each pair of versions is in one row only."""
    name = state["dependency"]["name"]
    lines = [
        f"| Minecraft | {name} | Release to use | Checked with |",
        "|---|---|---|---|",
    ]
    # Only the newest release that passed with a pair of versions is worth using.
    best = {}
    for entry in sorted(state["entries"], key=lambda e: order(e["release"])):
        best[entry["minecraft"], entry["dependency"]] = entry
    rows = []
    for release in sorted({e["release"] for e in best.values()}, key=order):
        entries = [e for e in best.values() if e["release"] == release]
        groups = {}
        for version in sorted({e["dependency"] for e in entries}, key=order):
            names = {e["minecraft"] for e in entries if e["dependency"] == version}
            groups.setdefault(tuple(sorted(names, key=order)), []).append(version)
        for names, supported in groups.items():
            others = {}
            for entry in entries:
                if entry["dependency"] in supported:
                    for other, version in entry["with"].items():
                        others.setdefault(other, set()).add(version)
            rows.append((release, names, supported, others))
    for release, names, supported, others in sorted(
        rows,
        key=lambda r: (max(map(order, r[1])), order(r[0]), max(map(order, r[2]))),
        reverse=True,
    ):
        link = f"https://github.com/{state['repository']}/releases/tag/{release}"
        tested = ", ".join(
            f"{other} {' / '.join(sorted(versions, key=order))}"
            for other, versions in others.items()
        )
        lines.append(
            f"| **{', '.join(group_minecraft(names, releases))}** "
            f"| **{', '.join(supported)}** | [{release}]({link}) | {tested} |"
        )
    if not rows:
        lines.append("| | | No combination has passed the check yet | |")
    lines += ["", f"Last automatic check: {state['last_check'] or 'none yet'}."]
    return "\n".join(lines)


def write_readme(state, releases):
    text = README.read_text(encoding="utf-8")
    start, end = text.index(BEGIN) + len(BEGIN), text.index(END)
    README.write_text(
        f"{text[:start]}\n{make_table(state, releases)}\n{text[end:]}", encoding="utf-8"
    )


def write_state(state):
    STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def candidates(state, release, releases):
    """Return untested pairs, and the newest dependency for each game version."""
    dependency = state["dependency"]
    tested = {
        (e["minecraft"], e["dependency"])
        for e in state["entries"]
        if e["release"] == release
    }
    everything = (
        None
        if dependency["per_minecraft"]
        else project_versions(dependency["slug"], loader=dependency["loader"])
    )
    pairs, newest = [], {}
    for minecraft in releases[releases.index(state["first_minecraft"]) :]:
        versions = everything or project_versions(
            dependency["slug"], minecraft, dependency["loader"]
        )
        for version in versions:
            name = short_version(version)
            if version["version_type"] != "release" and not dependency["betas"]:
                continue
            if order(name) < order(state["first_dependency"]):
                continue
            newest.setdefault(minecraft, name)
            if (minecraft, name) not in tested | {(m, n) for m, n, _ in pairs}:
                pairs.append((minecraft, name, version))
    return pairs, newest


def run_checks(state, release, artifact):
    """Check all candidates. Returns whether a new release of this project is needed."""
    import check

    releases = minecraft_releases()
    pairs, newest = candidates(state, release, releases)
    report, needs_release = [], False
    for minecraft, name, version in pairs:
        with tempfile.TemporaryDirectory(prefix="compat-") as folder:
            result = check.check(state, minecraft, version, artifact, Path(folder))
        label = f"Minecraft {minecraft}, {state['dependency']['name']} {name}"
        if result.passed:
            state["entries"].append(
                {
                    "release": release,
                    "minecraft": minecraft,
                    "dependency": name,
                    "with": result.versions,
                }
            )
            report.append(f"- PASSED: {label}")
        elif result.available:
            needs_release |= newest[minecraft] == name
            report.append(f"- FAILED: {label}\n\n```text\n{result.reason[-6000:]}\n```")
        else:
            report.append(f"- NOT POSSIBLE YET: {label}: {result.reason}")
        print(report[-1], flush=True)
    state["last_check"] = datetime.date.today().isoformat()
    write_state(state)
    write_readme(state, releases)
    text = "\n".join(report) or "There are no new versions to check."
    if needs_release:
        text += "\n\n**A new release is needed.** "
        text += "See `prompt for compatibility update.md`."
    print(text if not report else "")
    for variable, content in (
        ("GITHUB_STEP_SUMMARY", f"# Compatibility of release {release}\n\n{text}\n"),
        ("GITHUB_OUTPUT", f"needs_release={str(needs_release).lower()}\n"),
    ):
        if os.environ.get(variable):
            with open(os.environ[variable], "a", encoding="utf-8") as stream:
                stream.write(content)
    return needs_release


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("table", help="only write the table of the README")
    command = commands.add_parser("check", help="check untested versions")
    command.add_argument("--release", required=True, help="tag of the release to check")
    command.add_argument("--artifact", required=True, type=Path, help="file of it")
    command.add_argument(
        "--strict", action="store_true", help="exit with 1 if a new release is needed"
    )
    options = parser.parse_args()
    state = json.loads(STATE.read_text(encoding="utf-8"))
    if options.command == "table":
        write_readme(state, minecraft_releases())
        return 0
    needed = run_checks(state, options.release, options.artifact.resolve())
    return 1 if needed and options.strict else 0


if __name__ == "__main__":
    sys.exit(main())
