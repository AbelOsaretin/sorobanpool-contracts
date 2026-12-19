#!/usr/bin/env python3
"""Writes artifacts/errors.json (from the Error enums), artifacts/events.json (from docs/events.md),
bindings/errors.ts (TypeScript error code constants and types), and bindings/events.ts
(TypeScript event payload interfaces).
Consumed by the frontend error map, SDK consumers, and backend indexer fixtures."""
import glob, json, os, re, subprocess, sys
from error_ranges import validate_error_ranges
import docs_sync

# --check: verify committed docs/artifacts are up to date without writing anything (CI).
# --base-ref REF: also warn about events removed relative to artifacts/events.json at REF.
CHECK = "--check" in sys.argv
BASE_REF = sys.argv[sys.argv.index("--base-ref") + 1] if "--base-ref" in sys.argv else None

root = os.path.join(os.path.dirname(__file__), "..")
if not CHECK:
    os.makedirs(os.path.join(root, "artifacts"), exist_ok=True)
    os.makedirs(os.path.join(root, "bindings"), exist_ok=True)

def get_contracts_version() -> str:
    """Returns the git short sha or workspace version from Cargo.toml."""
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            stderr=subprocess.DEVNULL,
        ).decode().strip()
        if out:
            return out
    except Exception:
        pass
    cargo_path = os.path.join(root, "Cargo.toml")
    if os.path.exists(cargo_path):
        m = re.search(r'\[workspace\.package\][\s\S]*?version\s*=\s*"([^"]+)"', open(cargo_path).read())
        if m:
            return m.group(1)
    return "0.1.0"

contracts_version = get_contracts_version()

errors = []
for f in sorted(glob.glob(os.path.join(root, "contracts/*/src/lib.rs"))):
    # Use platform-neutral path handling; contributors also run this check on
    # Windows where the source path contains backslashes.
    contract = os.path.basename(os.path.dirname(os.path.dirname(f)))
    m = re.search(r"pub enum Error \{(.*?)\n\}", open(f).read(), re.S)
    if not m:
        continue
    for line in m.group(1).splitlines():
        mm = re.match(r"\s*(\w+)\s*=\s*(\d+),", line)
        if mm:
            errors.append({"code": int(mm.group(2)), "contract": contract, "name": mm.group(1)})
errors.sort(key=lambda e: e["code"])
try:
    validate_error_ranges(errors)
except ValueError as exc:
    raise SystemExit(f"invalid contract error ranges: {exc}") from exc

errors_payload = {
    "schemaVersion": 1,
    "contractsVersion": contracts_version,
    "errors": errors,
}
errors_md_path = os.path.join(root, "docs/errors.md")
errors_md = open(errors_md_path).read()
if CHECK:
    drift = docs_sync.check_errors_doc(errors_md, errors)
    if drift:
        raise SystemExit("docs/errors.md is out of date with the Error enums / artifacts/errors.json:\n  "
                         + "\n  ".join(drift) + f"\nTo fix: {docs_sync.FIX_HINT}.")
else:
    json.dump(errors_payload, open(os.path.join(root, "artifacts/errors.json"), "w"), indent=2)
    new_md = docs_sync.replace_errors_table(errors_md, errors)
    if new_md != errors_md:
        open(errors_md_path, "w").write(new_md)

events = docs_sync.parse_events_table(open(os.path.join(root, "docs/events.md")).read())

def emitted_from_source():
    """(contract_symbol, event_symbol) pairs the contracts really emit, parsed from emit(env, C, <event>, ...) calls."""
    out = set()
    # Map event constants from sp_common/src/events.rs
    const_map = {}
    ev_src = open(os.path.join(root, "crates/sp_common/src/events.rs")).read()
    for m in re.finditer(r'pub const (\w+):\s*Symbol\s*=\s*symbol_short!\("(\w+)"\);', ev_src):
        const_map[m.group(1)] = m.group(2)
    for m in re.finditer(r'pub const (\w+_STR):\s*&str\s*=\s*"(\w+)";', ev_src):
        const_map[m.group(1)] = m.group(2)
    for m in re.finditer(r'pub fn (\w+)\([^)]*\)\s*->\s*Symbol\s*\{\s*Symbol::new\([^,]+,\s*(\w+)\)', ev_src):
        const_map[m.group(1)] = const_map.get(m.group(2), m.group(1))

    for f in sorted(glob.glob(os.path.join(root, "contracts/*/src/lib.rs"))):
        src = open(f).read()
        m = re.search(r'const C: Symbol = symbol_short!\("(\w+)"\)', src)
        if not m:
            continue
        contract = m.group(1)
        for call in re.finditer(r"emit\(\s*&?env,\s*C,\s*([^,]+),", src):
            arg = call.group(1).strip()
            names = re.findall(r'symbol_short!\("(\w+)"\)', arg)
            if not names:
                names = re.findall(r'Symbol::new\([^,]+,\s*"(\w+)"\)', arg)
            if not names:
                fn_match = re.search(r'(?:events::)?(\w+)\(&env\)', arg)
                if fn_match and fn_match.group(1) in const_map:
                    names = [const_map[fn_match.group(1)]]
            if not names:
                c_match = re.search(r'(?:events::)?([A-Z0-9_]+)', arg)
                if c_match and c_match.group(1) in const_map:
                    names = [const_map[c_match.group(1)]]
            if not names and re.fullmatch(r"\w+", arg):
                # a variable, e.g. `let ev = if .. { events::A } else { events::B }`
                decl = re.search(r"let\s+%s\s*=([^;]+);" % re.escape(arg), src)
                if decl:
                    decl_str = decl.group(1)
                    names = re.findall(r'symbol_short!\("(\w+)"\)', decl_str)
                    if not names:
                        names = [const_map[c] for c in re.findall(r'(?:events::)?([A-Z0-9_]+)', decl_str) if c in const_map]
            if not names:
                raise SystemExit(f"cannot determine event name in {f}: emit(..., {arg}, ...)")
            for n in names:
                out.add((contract, n))
    return out

documented = {(e["contract"], e["event"]) for e in events}
emitted = emitted_from_source()
problems = []
for c, e in sorted(emitted - documented):
    problems.append(f"emitted but not in docs/events.md: {c}.{e}")
for c, e in sorted(documented - emitted):
    problems.append(f"in docs/events.md but never emitted: {c}.{e}")
if problems:
    raise SystemExit("docs/events.md is out of sync with the contracts:\n  " + "\n  ".join(problems))

events_payload = {
    "schemaVersion": 1,
    "contractsVersion": contracts_version,
    "events": events,
}
events_json_path = os.path.join(root, "artifacts/events.json")

def events_at_ref(ref):
    try:
        out = subprocess.check_output(["git", "show", f"{ref}:artifacts/events.json"], cwd=root, stderr=subprocess.DEVNULL)
        return json.loads(out)["events"]
    except Exception:
        return None

if BASE_REF:
    base = events_at_ref(BASE_REF)
    for c, e in (docs_sync.removed_events(base, events) if base is not None else []):
        # Indexers key on (contract, event); see the changelog policy in docs/events.md.
        print(f"::warning file=docs/events.md::event {c}.{e} was removed relative to {BASE_REF}; "
              "this breaks indexers. Only additive changes are allowed after mainnet (see Changelog in docs/events.md).")

if CHECK:
    drift = docs_sync.check_events_doc(events, json.load(open(events_json_path))["events"])
    if drift:
        raise SystemExit("artifacts/events.json is out of date with docs/events.md:\n  "
                         + "\n  ".join(drift) + f"\nTo fix: {docs_sync.FIX_HINT}.")
    print(f"docs/errors.md and docs/events.md are up to date ({len(errors)} errors, {len(events)} events)")
    raise SystemExit(0)
json.dump(events_payload, open(events_json_path, "w"), indent=2)

# --- Generate bindings/errors.ts ---
def pascal(s):
    return "".join(p.capitalize() for p in s.replace("-", "_").split("_"))

errors_by_contract = {}
for e in errors:
    c = e["contract"]
    if c not in errors_by_contract:
        errors_by_contract[c] = []
    errors_by_contract[c].append(e)

err_lines = [
    "// Code generated by scripts/export_artifacts.py. DO NOT EDIT.",
    "// Contract error code constants and TypeScript types for SorobanPool contracts.",
    "",
]

contract_code_types = []
for contract, err_list in errors_by_contract.items():
    pascal_name = pascal(contract)
    const_name = f"{pascal_name}Errors"
    type_name = f"{pascal_name}ErrorCode"
    contract_code_types.append(type_name)
    err_lines.append(f"export const {const_name} = {{")
    for err in err_list:
        name = err["name"]
        code = err["code"]
        err_lines.append(f"  {name}: {code},")
    err_lines.append("} as const;")
    err_lines.append("")
    err_lines.append(f"export type {type_name} = (typeof {const_name})[keyof typeof {const_name}];")
    err_lines.append("")

err_lines.append("export const ContractErrors = {")
for contract in errors_by_contract.keys():
    pascal_name = pascal(contract)
    err_lines.append(f"  {contract}: {pascal_name}Errors,")
err_lines.append("} as const;")
err_lines.append("")

union_str = " | ".join(contract_code_types)
err_lines.append(f"export type ContractErrorCode = {union_str};")
err_lines.append("")

errors_ts_path = os.path.join(root, "bindings/errors.ts")
with open(errors_ts_path, "w") as f:
    f.write("\n".join(err_lines))

# --- Generate bindings/events.ts ---
event_definitions = {
    ("config", "params"): ("'updated'", "{ platform_fee_bp: number }"),
    ("config", "paused"): ("string", "{ caller: string }"),
    ("config", "unpaused"): ("string", "{ caller: string }"),
    ("config", "upgraded"): ("'config'", "{ wasm_hash: string }"),
    ("config", "admin_proposed"): ("string", "{ new_admin: string }"),
    ("config", "admin_changed"): ("string", "{ new_admin: string; old_admin: string }"),
    ("registry", "user_reg"): ("string", "{ role: string }"),
    ("registry", "user_att"): ("string", "{ role: string; level: number }"),
    ("registry", "user_rev"): ("string", "{ role: string; reason: string }"),
    ("registry", "user_sus"): ("string", "{ role: string; reason: string }"),
    ("registry", "user_uns"): ("string", "{ role: string }"),
    ("rep", "rep_upd"): ("string", "{ role: string; event: string; tier: string | number }"),
    ("bond", "deposit"): ("string", "{ amount: bigint }"),
    ("bond", "withdraw"): ("string", "{ amount: bigint }"),
    ("bond", "slashed"): ("string", "{ amount: bigint }"),
    ("group_buy", "pool_new"): ("bigint", "{ organizer: string; supplier: string; offer_hash: string; hub_hash: string }"),
    ("group_buy", "committed"): ("bigint", "{ member: string; units: bigint; amount: bigint }"),
    ("group_buy", "commit_up"): ("bigint", "{ member: string; units: bigint; amount: bigint }"),
    ("group_buy", "withdrawn"): ("bigint", "{ member: string; refund: bigint }"),
    ("group_buy", "tier_up"): ("bigint", "{ tier_index: number; total_units: bigint }"),
    ("group_buy", "filled"): ("bigint", "{ total_units: bigint; final_price: bigint }"),
    ("group_buy", "expired"): ("bigint", "{ total_units: bigint }"),
    ("group_buy", "cancelled"): ("bigint", "{ caller: string }"),
    ("group_buy", "accepted"): ("bigint", "{ supplier: string }"),
    ("group_buy", "rejected"): ("bigint", "{ supplier: string; reason?: string }"),
    ("group_buy", "advance"): ("bigint", "{ amount: bigint }"),
    ("group_buy", "dispatch"): ("bigint", "{ waybill_hash?: string }"),
    ("group_buy", "failed"): ("bigint", "{ reason: 'no_accept' | 'no_deliv' | string }"),
    ("group_buy", "delivered"): ("bigint", "{ received_units: bigint; evidence_hash: string }"),
    ("group_buy", "shortfall"): ("bigint", "{ missing_units: bigint }"),
    ("group_buy", "alloc_ok"): ("bigint", "{ received_units: bigint }"),
    ("group_buy", "pickup"): ("bigint", "{ member: string }"),
    ("group_buy", "settled"): ("bigint", "{ supplier_net: bigint; platform_fee: bigint; organizer_fee: bigint }"),
    ("group_buy", "refund"): ("bigint", "{ member: string; amount: bigint }"),
    ("disputes", "d_open"): ("bigint", "{ pool_id: bigint; opener: string; claimed_amount: bigint }"),
    ("disputes", "d_evid"): ("bigint", "{ party: string; evidence_hash: string }"),
    ("disputes", "d_resolve"): ("bigint", "{ arbiter: string; reasoning_hash: string }"),
    ("disputes", "d_timeout"): ("bigint", "{ timeout: true }"),
    ("wallet", "key_add"): ("string", "Record<string, never>"),
    ("wallet", "key_rm"): ("string", "Record<string, never>"),
}

ev_lines = [
    "// Code generated by scripts/export_artifacts.py. DO NOT EDIT.",
    "// Event payload TypeScript types corresponding to docs/events.md",
    "",
]

event_types = []
for e in events:
    contract = e["contract"]
    event = e["event"]
    c_pascal = pascal(contract)
    ev_pascal = pascal(event)
    interface_name = f"{c_pascal}{ev_pascal}Event"
    event_types.append(interface_name)

    key_type, data_type = event_definitions.get((contract, event), ("string | bigint", "Record<string, unknown>"))

    ev_lines.append(f"export interface {interface_name} {{")
    ev_lines.append(f"  contract: '{contract}';")
    ev_lines.append(f"  event: '{event}';")
    ev_lines.append(f"  key: {key_type};")
    ev_lines.append(f"  data: {data_type};")
    ev_lines.append("}")
    ev_lines.append("")

union_str = "\n  | ".join(event_types)
ev_lines.append(f"export type ContractEvent =\n  | {union_str};")
ev_lines.append("")

# Example fixture of a decoded event payload
ev_lines.append("/**")
ev_lines.append(" * Sample decoded event fixture for testing and verification.")
ev_lines.append(" */")
ev_lines.append("export const SampleDecodedEventFixture: GroupBuySettledEvent = {")
ev_lines.append("  contract: 'group_buy',")
ev_lines.append("  event: 'settled',")
ev_lines.append("  key: 101n,")
ev_lines.append("  data: {")
ev_lines.append("    supplier_net: 4750000000n,")
ev_lines.append("    platform_fee: 125000000n,")
ev_lines.append("    organizer_fee: 125000000n,")
ev_lines.append("  },")
ev_lines.append("};")
ev_lines.append("")

events_ts_path = os.path.join(root, "bindings/events.ts")
with open(events_ts_path, "w") as f:
    f.write("\n".join(ev_lines))

print(f"{len(errors)} errors, {len(events)} events (docs match the contracts, schemaVersion: 1, contractsVersion: {contracts_version})")
print(f"Generated {errors_ts_path}")
print(f"Generated {events_ts_path}")
