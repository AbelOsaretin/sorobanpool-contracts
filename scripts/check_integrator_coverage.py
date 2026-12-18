#!/usr/bin/env python3
"""Fails when a public contract function is missing from the integrator guide (#371).

Public entry points are the `pub fn` items inside each `#[contractimpl]` block in
`contracts/*/src/lib.rs`. Names starting with `__` (the constructor) are skipped.
A function counts as documented when its name appears as a whole word in
`docs/integrator-guide.md`.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "docs" / "integrator-guide.md"
PUB_FN = re.compile(r"^\s*pub fn (\w+)\b", re.MULTILINE)


def public_functions(source: str) -> list[str]:
    names: list[str] = []
    for marker in re.finditer(r"^#\[contractimpl\]", source, re.MULTILINE):
        open_brace = source.index("{", marker.end())
        close = re.search(r"^}", source[open_brace:], re.MULTILINE)
        block = source[open_brace : open_brace + close.start()] if close else source[open_brace:]
        names.extend(match.group(1) for match in PUB_FN.finditer(block))
    return names


def main() -> int:
    guide = GUIDE.read_text(encoding="utf-8")
    missing: list[str] = []
    for lib in sorted((ROOT / "contracts").glob("*/src/lib.rs")):
        for name in public_functions(lib.read_text(encoding="utf-8")):
            if name.startswith("__"):
                continue
            if not re.search(rf"\b{re.escape(name)}\b", guide):
                missing.append(f"{lib.relative_to(ROOT)}: {name}")
    if missing:
        print("Public contract functions missing from docs/integrator-guide.md:")
        for entry in missing:
            print(f"  - {entry}")
        return 1
    print("All public contract functions are documented in docs/integrator-guide.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
