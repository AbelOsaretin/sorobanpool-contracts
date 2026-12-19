import unittest

import glob
import os
import re

from error_ranges import ERROR_RANGES, validate_error_ranges

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def source_errors():
    """Every `(contract, code, name)` declared in contracts/*/src/lib.rs."""
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "contracts/*/src/lib.rs"))):
        contract = os.path.basename(os.path.dirname(os.path.dirname(f)))
        m = re.search(r"pub enum Error \{(.*?)\n\}", open(f).read(), re.S)
        if not m:
            continue
        for line in m.group(1).splitlines():
            mm = re.match(r"\s*(\w+)\s*=\s*(\d+),", line)
            if mm:
                out.append({"contract": contract, "code": int(mm.group(2)), "name": mm.group(1)})
    return out


class ErrorRangeTests(unittest.TestCase):
    def test_current_style_codes_are_accepted(self):
        validate_error_ranges([
            {"contract": "config", "code": 100},
            {"contract": "group_buy", "code": 343},
            {"contract": "smart_wallet", "code": 704},
        ])

    def test_duplicate_code_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_error_ranges([
                {"contract": "config", "code": 100},
                {"contract": "config", "code": 100},
            ])

    def test_out_of_range_code_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            validate_error_ranges([{"contract": "disputes", "code": 399}])

    def test_duplicate_code_across_contracts_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate error code 100"):
            validate_error_ranges([
                {"contract": "config", "code": 100},
                {"contract": "registry", "code": 100},
            ])

    def test_duplicate_name_in_a_contract_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate error name"):
            validate_error_ranges([
                {"contract": "config", "code": 100, "name": "NotAdmin"},
                {"contract": "config", "code": 101, "name": "NotAdmin"},
            ])

    def test_namespaces_do_not_overlap(self):
        ranges = sorted((r.start, r.stop, c) for c, r in ERROR_RANGES.items())
        for (_, stop, a), (start, _, b) in zip(ranges, ranges[1:]):
            self.assertLessEqual(stop, start, f"{a} and {b} ranges overlap")

    def test_contract_sources_pass_validation(self):
        validate_error_ranges(source_errors())

    def test_docs_table_matches_contract_sources(self):
        rows = set()
        for line in open(os.path.join(ROOT, "docs/errors.md")):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) == 3 and cells[0].isdigit():
                rows.add((int(cells[0]), cells[1], cells[2]))
        declared = {(e["code"], e["contract"], e["name"]) for e in source_errors()}
        self.assertEqual(declared - rows, set(), "errors missing from docs/errors.md")
        self.assertEqual(rows - declared, set(), "docs/errors.md lists errors the contracts lack")


if __name__ == "__main__":
    unittest.main()
