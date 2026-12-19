#!/usr/bin/env python3
"""
Compares the wasm hashes recorded in deployments/<network>.json with the code actually deployed
on-chain and, optionally, with a local build.

    scripts/compare_wasm_hashes.py testnet [--rpc-url URL] [--wasm-dir target/wasm32v1-none/release]

For each contract the on-chain hash is read from the contract instance ledger entry through the
RPC `getLedgerEntries` method. `smartWallet` is uploaded code with no instance, so its hash is
checked by looking up the contract-code entry. With `--wasm-dir`, the sha256 of each built
`<name>.wasm` is compared too, which is how operators verify a deployment against a tagged build.

Exits 1 on any mismatch or lookup failure, 0 when everything matches. Standard library only.
"""
import argparse
import base64
import hashlib
import json
import struct
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEPLOYMENTS_DIR = ROOT / "deployments"
DEFAULT_WASM_DIR = ROOT / "target" / "wasm32v1-none" / "release"
DEFAULT_RPC = {
    "testnet": "https://soroban-testnet.stellar.org",
    "local": "http://localhost:8000/rpc",
}

# XDR discriminants (stellar-xdr).
LEDGER_ENTRY_CONTRACT_DATA = 6
LEDGER_ENTRY_CONTRACT_CODE = 7
SC_ADDRESS_CONTRACT = 1
SCV_CONTRACT_INSTANCE = 19
SCV_LEDGER_KEY_CONTRACT_INSTANCE = 20
DURABILITY_PERSISTENT = 1
EXECUTABLE_WASM = 0
EXECUTABLE_STELLAR_ASSET = 1

OK, MISMATCH, ERROR = "ok", "MISMATCH", "ERROR"


def crc16_xmodem(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def decode_contract_id(strkey: str) -> bytes:
    """Decodes a `C...` strkey to its 32-byte contract hash, verifying version and checksum."""
    raw = base64.b32decode(strkey + "=" * (-len(strkey) % 8))
    if len(raw) != 35 or raw[0] != 2 << 3:
        raise ValueError(f"not a contract address: {strkey}")
    payload, checksum = raw[:33], struct.unpack("<H", raw[33:])[0]
    if crc16_xmodem(payload) != checksum:
        raise ValueError(f"bad checksum in contract address: {strkey}")
    return payload[1:]


def contract_instance_key(contract_id: str) -> str:
    """base64 XDR of the LedgerKey for a contract's instance entry."""
    xdr = struct.pack(">II", LEDGER_ENTRY_CONTRACT_DATA, SC_ADDRESS_CONTRACT)
    xdr += decode_contract_id(contract_id)
    xdr += struct.pack(">II", SCV_LEDGER_KEY_CONTRACT_INSTANCE, DURABILITY_PERSISTENT)
    return base64.b64encode(xdr).decode()


def contract_code_key(wasm_hash: str) -> str:
    """base64 XDR of the LedgerKey for an uploaded wasm's contract-code entry."""
    xdr = struct.pack(">I", LEDGER_ENTRY_CONTRACT_CODE) + bytes.fromhex(wasm_hash)
    return base64.b64encode(xdr).decode()


def parse_instance_wasm_hash(entry_xdr: str):
    """Returns the wasm hash (hex) of a contract-instance entry, or None for a Stellar asset
    contract, which has no wasm."""
    raw = base64.b64decode(entry_xdr)
    # type, ext, ScAddress(type + hash), key ScVal, durability, val ScVal type, executable type
    entry_type, _ext, address_type = struct.unpack(">III", raw[:12])
    if entry_type != LEDGER_ENTRY_CONTRACT_DATA or address_type != SC_ADDRESS_CONTRACT:
        raise ValueError("response is not a contract data entry")
    pos = 12 + 32
    key_type, _durability, val_type, executable = struct.unpack(">IIII", raw[pos : pos + 16])
    if key_type != SCV_LEDGER_KEY_CONTRACT_INSTANCE or val_type != SCV_CONTRACT_INSTANCE:
        raise ValueError("response is not a contract instance entry")
    pos += 16
    if executable == EXECUTABLE_STELLAR_ASSET:
        return None
    if executable != EXECUTABLE_WASM:
        raise ValueError(f"unknown contract executable type {executable}")
    return raw[pos : pos + 32].hex()


def rpc_get_ledger_entries(rpc_url: str, key_xdr: str) -> list:
    """Default RPC transport; tests inject a stub with the same signature."""
    body = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "getLedgerEntries", "params": {"keys": [key_xdr]}}
    ).encode()
    req = urllib.request.Request(
        rpc_url,
        data=body,
        headers={"content-type": "application/json", "user-agent": "sorobanpool-compare-wasm-hashes/1"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    if "error" in payload:
        raise RuntimeError(f"RPC error: {payload['error']}")
    return payload["result"].get("entries") or []


def fetch_onchain_hash(fetch, rpc_url: str, contract_id: str):
    entries = fetch(rpc_url, contract_instance_key(contract_id))
    if not entries:
        raise LookupError("contract instance not found on this network")
    return parse_instance_wasm_hash(entries[0]["xdr"])


def code_exists(fetch, rpc_url: str, wasm_hash: str) -> bool:
    return bool(fetch(rpc_url, contract_code_key(wasm_hash)))


def local_build_hash(wasm_dir: Path, name: str):
    wasm = wasm_dir / f"{name}.wasm"
    return hashlib.sha256(wasm.read_bytes()).hexdigest() if wasm.is_file() else None


def compare(deployment: dict, fetch, rpc_url: str, wasm_dir=None) -> list:
    """Returns rows of (name, status, detail); status is ok, MISMATCH or ERROR."""
    rows = []
    for name, entry in deployment.get("contracts", {}).items():
        recorded = entry["wasmHash"].lower()
        try:
            onchain = fetch_onchain_hash(fetch, rpc_url, entry["id"])
        except Exception as e:
            rows.append((name, ERROR, f"on-chain lookup failed: {e}"))
            continue
        problems = []
        if onchain is None:
            problems.append("on-chain contract is a Stellar asset contract, not wasm")
        elif onchain != recorded:
            problems.append(f"recorded {recorded} != on-chain {onchain}")
        if wasm_dir is not None:
            built = local_build_hash(wasm_dir, name)
            if built is None:
                problems.append(f"no local build at {wasm_dir / (name + '.wasm')}")
            elif built != recorded:
                problems.append(f"recorded {recorded} != local build {built}")
        rows.append((name, MISMATCH, "; ".join(problems)) if problems else (name, OK, recorded))

    wallet = (deployment.get("smartWallet") or {}).get("wasmHash")
    if wallet:
        wallet = wallet.lower()
        try:
            found = code_exists(fetch, rpc_url, wallet)
        except Exception as e:
            rows.append(("smartWallet", ERROR, f"on-chain lookup failed: {e}"))
        else:
            problems = [] if found else [f"wasm {wallet} is not uploaded on-chain"]
            if wasm_dir is not None:
                built = local_build_hash(wasm_dir, "smart_wallet")
                if built is None:
                    problems.append(f"no local build at {wasm_dir / 'smart_wallet.wasm'}")
                elif built != wallet:
                    problems.append(f"recorded {wallet} != local build {built}")
            rows.append(
                ("smartWallet", MISMATCH, "; ".join(problems)) if problems else ("smartWallet", OK, wallet)
            )
    return rows


def main(argv=None, fetch=rpc_get_ledger_entries) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("network", help="deployment to check: reads deployments/<network>.json")
    ap.add_argument("--rpc-url", help="Soroban RPC endpoint (default per network where known)")
    ap.add_argument(
        "--wasm-dir",
        type=Path,
        nargs="?",
        const=DEFAULT_WASM_DIR,
        help="also compare against locally built wasm files (default dir: target/wasm32v1-none/release)",
    )
    ap.add_argument("--deployments-dir", type=Path, default=DEPLOYMENTS_DIR, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    path = args.deployments_dir / f"{args.network}.json"
    try:
        deployment = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 1
    rpc_url = args.rpc_url or DEFAULT_RPC.get(args.network)
    if not rpc_url:
        print(f"error: pass --rpc-url for network '{args.network}'", file=sys.stderr)
        return 1
    if not deployment.get("contracts") and not deployment.get("smartWallet"):
        print(f"error: {path.name} records no deployed contracts to compare", file=sys.stderr)
        return 1

    rows = compare(deployment, fetch, rpc_url, args.wasm_dir)
    for name, status, detail in rows:
        print(f"{status:<8} {name:<14} {detail}")
    bad = [r for r in rows if r[1] != OK]
    if bad:
        print(f"\n{len(bad)} of {len(rows)} entries do not match.", file=sys.stderr)
        return 1
    print(f"\nAll {len(rows)} entries match.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
