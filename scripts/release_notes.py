#!/usr/bin/env python3
"""
Prints the CHANGELOG.md section for a release tag (Keep a Changelog format).

    scripts/release_notes.py v0.1.0 [--changelog CHANGELOG.md] [--out notes.md]

`v0.1.0` (or `0.1.0`) selects the `## [0.1.0]` heading, with or without a trailing date. Fails if
the section is missing or empty so a tag cannot be released without notes.
Standard library only.
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEADING_RE = re.compile(r"^##\s+\[([^\]]+)\]")


def extract_notes(changelog: str, tag: str) -> str:
    version = tag[1:] if tag.startswith("v") else tag
    if not version:
        raise ValueError("empty version")

    lines = changelog.splitlines()
    start = None
    for i, line in enumerate(lines):
        m = HEADING_RE.match(line)
        if m and m.group(1).strip().lower() == version.lower():
            start = i + 1
            break
    if start is None:
        raise ValueError(f"no '## [{version}]' section in changelog")

    end = len(lines)
    for j in range(start, len(lines)):
        if HEADING_RE.match(lines[j]) or lines[j].startswith("[") and "]: " in lines[j]:
            end = j
            break

    body = "\n".join(lines[start:end]).strip()
    if not body:
        raise ValueError(f"section '## [{version}]' is empty")
    return body + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tag", help="release tag, e.g. v0.1.0")
    ap.add_argument("--changelog", type=Path, default=ROOT / "CHANGELOG.md")
    ap.add_argument("--out", type=Path, help="write notes here instead of stdout")
    args = ap.parse_args()

    try:
        notes = extract_notes(args.changelog.read_text(encoding="utf-8"), args.tag)
    except (OSError, ValueError) as e:
        print(f"error: {args.tag}: {e}", file=sys.stderr)
        return 1

    if args.out:
        args.out.write_text(notes, encoding="utf-8")
    else:
        sys.stdout.write(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
