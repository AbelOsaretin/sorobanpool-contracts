"""Pure helpers that keep docs/errors.md and docs/events.md in sync with the exported artifacts."""
import re

ERRORS_HEADER = "| Code | Contract | Name |"
FIX_HINT = "run `python3 scripts/export_artifacts.py` and commit the result"


def render_errors_table(errors):
    """Markdown table for the (code-sorted) error list."""
    lines = [ERRORS_HEADER, "|---|---|---|"]
    for e in sorted(errors, key=lambda e: e["code"]):
        lines.append(f"| {e['code']} | {e['contract']} | {e['name']} |")
    return "\n".join(lines)


def _errors_table_span(md):
    """(start, end) character offsets of the errors table in `md`, or None."""
    start = md.find(ERRORS_HEADER)
    if start < 0:
        return None
    end = start
    for line in md[start:].splitlines(keepends=True):
        if not line.startswith("|"):
            break
        end += len(line)
    return start, end


def replace_errors_table(md, errors):
    """`md` with the errors table regenerated from `errors`."""
    span = _errors_table_span(md)
    if span is None:
        raise ValueError(f"docs/errors.md has no `{ERRORS_HEADER}` table")
    start, end = span
    trailing = "\n" if md[start:end].endswith("\n") else ""
    return md[:start] + render_errors_table(errors) + trailing + md[end:]


def check_errors_doc(md, errors):
    """Problems (empty if in sync) between the committed errors table and `errors`."""
    span = _errors_table_span(md)
    if span is None:
        return [f"docs/errors.md has no `{ERRORS_HEADER}` table"]
    committed = md[span[0]:span[1]].strip()
    expected = render_errors_table(errors)
    if committed == expected:
        return []
    have, want = set(committed.splitlines()), set(expected.splitlines())
    problems = [f"docs/errors.md is missing row: {r}" for r in expected.splitlines() if r not in have]
    problems += [f"docs/errors.md has stale row: {r}" for r in committed.splitlines() if r not in want]
    return problems or ["docs/errors.md table rows are out of order"]


def parse_events_table(md):
    """Event rows from the docs/events.md table; `a` / `b` in one cell is split into two events."""
    events = []
    for line in md.splitlines():
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0] not in ("Contract", "---") and not cells[0].startswith("-"):
            for sym in re.split(r"`? / `?", cells[1]):
                events.append({"contract": cells[0], "event": sym.strip("` "),
                               "key": cells[2].replace("`", ""), "data": cells[3].replace("`", "")})
    return events


def check_events_doc(events, committed):
    """Problems between events parsed from docs/events.md and the committed artifacts/events.json list."""
    have = {(e["contract"], e["event"]): e for e in committed}
    want = {(e["contract"], e["event"]): e for e in events}
    problems = [f"artifacts/events.json is missing event from docs/events.md: {c}.{n}" for c, n in sorted(want.keys() - have.keys())]
    problems += [f"artifacts/events.json has event not in docs/events.md: {c}.{n}" for c, n in sorted(have.keys() - want.keys())]
    problems += [f"artifacts/events.json differs from docs/events.md for {c}.{n}"
                 for (c, n) in sorted(want.keys() & have.keys()) if want[(c, n)] != have[(c, n)]]
    return problems


def removed_events(old, new):
    """(contract, event) pairs present in `old` but absent from `new`: breaking for indexers."""
    return sorted({(e["contract"], e["event"]) for e in old} - {(e["contract"], e["event"]) for e in new})
