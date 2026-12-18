import base64
import hashlib
import json
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

import compare_wasm_hashes as cwh

CONFIG_ID = "CCMCEWYED4Z5JNRV57VTSXA7FISK7EYST7RUP3LPAINXMO3QNGKGRDAN"
REGISTRY_ID = "CDASLXELXFN4MFBRHHG2MC75KLI4EVU7Y5RQKMTJINGXF2PJOELZOTEA"
CONFIG_HASH = "27" * 32
REGISTRY_HASH = "b0" * 32
WALLET_HASH = "8d" * 32


def instance_entry_xdr(contract_id, wasm_hash=None):
    """A getLedgerEntries `xdr` payload for a contract instance (wasm, or SAC when None)."""
    out = struct.pack(">III", 6, 0, 1)  # entry type, ext, ScAddress contract
    out += cwh.decode_contract_id(contract_id)
    out += struct.pack(">II", 20, 1)  # key: ledger-key-contract-instance, persistent
    out += struct.pack(">I", 19)  # val: ScContractInstance
    if wasm_hash is None:
        out += struct.pack(">I", 1)  # stellar asset executable
        out += struct.pack(">I", 0)  # empty storage
    else:
        out += struct.pack(">I", 0) + bytes.fromhex(wasm_hash)
        out += struct.pack(">I", 0)  # no storage map
    return base64.b64encode(out).decode()


class StubRpc:
    """Offline stand-in for the RPC: maps request keys to canned ledger entries."""

    def __init__(self, instances, uploaded=()):
        self.responses = {
            cwh.contract_instance_key(cid): [{"xdr": instance_entry_xdr(cid, h)}]
            for cid, h in instances.items()
        }
        for h in uploaded:
            self.responses[cwh.contract_code_key(h)] = [{"xdr": "AAAA"}]
        self.calls = []

    def __call__(self, rpc_url, key_xdr):
        self.calls.append((rpc_url, key_xdr))
        return self.responses.get(key_xdr, [])


def deployment():
    return {
        "network": "testnet",
        "contracts": {
            "config": {"id": CONFIG_ID, "wasmHash": CONFIG_HASH},
            "registry": {"id": REGISTRY_ID, "wasmHash": REGISTRY_HASH},
        },
        "smartWallet": {"wasmHash": WALLET_HASH},
    }


def statuses(rows):
    return {name: status for name, status, _ in rows}


class XdrTests(unittest.TestCase):
    def test_strkey_roundtrip_checksum(self):
        self.assertEqual(len(cwh.decode_contract_id(CONFIG_ID)), 32)

    def test_corrupted_strkey_is_rejected(self):
        bad = CONFIG_ID[:-1] + ("A" if CONFIG_ID[-1] != "A" else "B")
        with self.assertRaises(ValueError):
            cwh.decode_contract_id(bad)

    def test_account_address_is_rejected(self):
        with self.assertRaises(ValueError):
            cwh.decode_contract_id("GBCF4N3U6ZQX2I5U2WSP4CR54YIXMBCSHESZVVB7K7ZNCZ3EYNO6AUJQ")

    def test_instance_key_layout(self):
        raw = base64.b64decode(cwh.contract_instance_key(CONFIG_ID))
        self.assertEqual(struct.unpack(">II", raw[:8]), (6, 1))
        self.assertEqual(raw[8:40], cwh.decode_contract_id(CONFIG_ID))
        self.assertEqual(struct.unpack(">II", raw[40:]), (20, 1))

    def test_parse_instance_hash(self):
        self.assertEqual(
            cwh.parse_instance_wasm_hash(instance_entry_xdr(CONFIG_ID, CONFIG_HASH)), CONFIG_HASH
        )

    def test_parse_stellar_asset_contract_has_no_wasm(self):
        self.assertIsNone(cwh.parse_instance_wasm_hash(instance_entry_xdr(CONFIG_ID, None)))


class CompareTests(unittest.TestCase):
    def rpc(self, **overrides):
        instances = {CONFIG_ID: CONFIG_HASH, REGISTRY_ID: REGISTRY_HASH}
        instances.update(overrides)
        return StubRpc(instances, uploaded=[WALLET_HASH])

    def test_all_match(self):
        rows = cwh.compare(deployment(), self.rpc(), "http://stub")
        self.assertEqual(statuses(rows), {"config": "ok", "registry": "ok", "smartWallet": "ok"})

    def test_onchain_mismatch_is_reported_with_both_hashes(self):
        rows = cwh.compare(deployment(), self.rpc(**{REGISTRY_ID: "ff" * 32}), "http://stub")
        self.assertEqual(statuses(rows)["registry"], "MISMATCH")
        detail = dict((n, d) for n, _, d in rows)["registry"]
        self.assertIn(REGISTRY_HASH, detail)
        self.assertIn("ff" * 32, detail)
        self.assertEqual(statuses(rows)["config"], "ok")

    def test_missing_contract_is_an_error(self):
        stub = StubRpc({CONFIG_ID: CONFIG_HASH}, uploaded=[WALLET_HASH])
        rows = cwh.compare(deployment(), stub, "http://stub")
        self.assertEqual(statuses(rows)["registry"], "ERROR")

    def test_wallet_code_not_uploaded_is_a_mismatch(self):
        stub = StubRpc({CONFIG_ID: CONFIG_HASH, REGISTRY_ID: REGISTRY_HASH})
        self.assertEqual(statuses(cwh.compare(deployment(), stub, "x"))["smartWallet"], "MISMATCH")

    def test_stellar_asset_contract_is_a_mismatch(self):
        rows = cwh.compare(deployment(), self.rpc(**{CONFIG_ID: None}), "http://stub")
        self.assertEqual(statuses(rows)["config"], "MISMATCH")

    def test_rpc_failure_is_an_error_not_a_crash(self):
        def boom(url, key):
            raise OSError("connection refused")

        rows = cwh.compare(deployment(), boom, "http://stub")
        self.assertTrue(all(s == "ERROR" for s in statuses(rows).values()))

    def test_local_build_is_compared(self):
        with tempfile.TemporaryDirectory() as tmp:
            wasm_dir = Path(tmp)
            built = b"config build"
            (wasm_dir / "config.wasm").write_bytes(built)
            rows = cwh.compare(deployment(), self.rpc(), "x", wasm_dir)
            by_name = dict((n, (s, d)) for n, s, d in rows)
            self.assertEqual(by_name["config"][0], "MISMATCH")
            self.assertIn(hashlib.sha256(built).hexdigest(), by_name["config"][1])
            self.assertIn("no local build", by_name["registry"][1])


class CliTests(unittest.TestCase):
    def run_cli(self, deployment_data, stub, *extra):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "testnet.json").write_text(json.dumps(deployment_data))
            out, err = StringIO(), StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cwh.main(
                    ["testnet", "--deployments-dir", tmp, "--rpc-url", "http://stub", *extra],
                    fetch=stub,
                )
            return code, out.getvalue(), err.getvalue()

    def test_exit_zero_when_matching(self):
        stub = StubRpc({CONFIG_ID: CONFIG_HASH, REGISTRY_ID: REGISTRY_HASH}, [WALLET_HASH])
        code, out, _ = self.run_cli(deployment(), stub)
        self.assertEqual(code, 0)
        self.assertIn("All 3 entries match.", out)
        self.assertEqual({url for url, _ in stub.calls}, {"http://stub"})

    def test_exit_one_and_report_on_mismatch(self):
        stub = StubRpc({CONFIG_ID: "ee" * 32, REGISTRY_ID: REGISTRY_HASH}, [WALLET_HASH])
        code, out, err = self.run_cli(deployment(), stub)
        self.assertEqual(code, 1)
        self.assertIn("MISMATCH config", out)
        self.assertIn("1 of 3 entries do not match.", err)

    def test_empty_deployment_is_refused(self):
        code, _, err = self.run_cli({"network": "testnet", "contracts": {}}, StubRpc({}))
        self.assertEqual(code, 1)
        self.assertIn("no deployed contracts", err)


if __name__ == "__main__":
    unittest.main()
