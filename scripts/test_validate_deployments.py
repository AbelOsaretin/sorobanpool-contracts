import json
import tempfile
import unittest
from pathlib import Path

from validate_deployments import find_duplicate_addresses, validate_deployment

A = "C" + "A" * 55
B = "C" + "B" * 55
D = "C" + "D" * 55
G = "G" + "A" * 55
HASH = "0" * 64


def deployment(network="testnet", **overrides):
    data = {
        "network": network,
        "contracts": {
            "config": {"id": A, "wasmHash": HASH},
            "registry": {"id": B, "wasmHash": HASH},
        },
    }
    data.update(overrides)
    return data


def validate(data, filename="testnet.json"):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / filename
        path.write_text(json.dumps(data), encoding="utf-8")
        return validate_deployment(path)


class DuplicateAddressTests(unittest.TestCase):
    def test_distinct_addresses_pass(self):
        self.assertEqual(validate(deployment()), [])

    def test_same_id_for_two_contracts_is_rejected(self):
        data = deployment()
        data["contracts"]["registry"]["id"] = A
        errors = validate(data)
        self.assertEqual(
            errors,
            [f"duplicate address {A} assigned to contracts.config.id and contracts.registry.id"],
        )

    def test_three_way_duplicate_names_every_slot(self):
        data = deployment()
        data["contracts"]["disputes"] = {"id": A, "wasmHash": HASH}
        data["contracts"]["registry"]["id"] = A
        [error] = find_duplicate_addresses(data)
        for slot in ("config", "registry", "disputes"):
            self.assertIn(f"contracts.{slot}.id", error)

    def test_contract_id_colliding_with_usdc_is_rejected(self):
        errors = validate(deployment(usdc=B))
        self.assertEqual(
            errors, [f"address {B} of contracts.registry.id is also used as usdc"]
        )

    def test_admin_equal_to_treasury_is_allowed(self):
        self.assertEqual(validate(deployment(admin=G, treasury=G)), [])

    def test_shared_wasm_hash_is_allowed(self):
        # Both fixtures already share HASH: identical code at different addresses is fine.
        self.assertEqual(find_duplicate_addresses(deployment()), [])

    def test_empty_contracts_pass(self):
        self.assertEqual(validate(deployment(contracts={})), [])


class NetworkFilenameTests(unittest.TestCase):
    def test_matching_network_passes(self):
        self.assertEqual(validate(deployment("mainnet"), "mainnet.json"), [])

    def test_mismatched_network_is_rejected(self):
        errors = validate(deployment("testnet"), "mainnet.json")
        self.assertEqual(len(errors), 1)
        self.assertIn("network 'testnet' does not match filename 'mainnet.json'", errors[0])
        self.assertIn('expected "network": "mainnet"', errors[0])

    def test_unknown_network_reports_enum_error_only(self):
        errors = validate(deployment("devnet"), "devnet.json")
        self.assertEqual(len(errors), 1)
        self.assertIn("Invalid network 'devnet'", errors[0])


class ExistingChecksTests(unittest.TestCase):
    def test_bad_contract_id_is_rejected(self):
        data = deployment()
        data["contracts"]["config"]["id"] = "not-an-address"
        self.assertTrue(any("config.id" in e for e in validate(data)))

    def test_bad_wasm_hash_is_rejected(self):
        data = deployment()
        data["contracts"]["config"]["wasmHash"] = "abc"
        self.assertTrue(any("config.wasmHash" in e for e in validate(data)))

    def test_committed_deployments_are_valid(self):
        root = Path(__file__).resolve().parent.parent / "deployments"
        for f in root.glob("*.json"):
            if f.name != "schema.json":
                self.assertEqual(validate_deployment(f), [], f.name)


if __name__ == "__main__":
    unittest.main()
