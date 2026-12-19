import unittest

import docs_sync

ERRORS = [
    {"code": 101, "contract": "config", "name": "NotAdminOrGuardian"},
    {"code": 100, "contract": "config", "name": "NotAdmin"},
]
DOC = "# Errors\n\n" + docs_sync.render_errors_table(ERRORS) + "\n\nTrailing prose.\n"


class ErrorsDocTests(unittest.TestCase):
    def test_in_sync_table_has_no_problems(self):
        self.assertEqual(docs_sync.check_errors_doc(DOC, ERRORS), [])

    def test_missing_row_is_reported(self):
        drifted = DOC.replace("| 101 | config | NotAdminOrGuardian |\n", "")
        problems = docs_sync.check_errors_doc(drifted, ERRORS)
        self.assertEqual(len(problems), 1)
        self.assertIn("missing row", problems[0])
        self.assertIn("NotAdminOrGuardian", problems[0])

    def test_stale_row_is_reported(self):
        drifted = DOC.replace("| 100 | config | NotAdmin |", "| 100 | config | NotAdmin |\n| 999 | config | Gone |")
        self.assertTrue(any("stale row" in p and "Gone" in p for p in docs_sync.check_errors_doc(drifted, ERRORS)))

    def test_replace_fixes_drift_and_keeps_prose(self):
        drifted = DOC.replace("NotAdminOrGuardian", "Renamed")
        fixed = docs_sync.replace_errors_table(drifted, ERRORS)
        self.assertEqual(fixed, DOC)
        self.assertTrue(fixed.endswith("Trailing prose.\n"))

    def test_missing_table_is_an_error(self):
        with self.assertRaises(ValueError):
            docs_sync.replace_errors_table("# nothing here\n", ERRORS)


EVENTS_MD = """| Contract | Event symbol | Key | Data |
|---|---|---|---|
| config | `paused` / `unpaused` | scope | caller |
| bond | `deposit` | supplier | amount |
"""


class EventsDocTests(unittest.TestCase):
    def test_parse_splits_combined_symbols(self):
        events = docs_sync.parse_events_table(EVENTS_MD)
        self.assertEqual([(e["contract"], e["event"]) for e in events],
                         [("config", "paused"), ("config", "unpaused"), ("bond", "deposit")])

    def test_in_sync(self):
        events = docs_sync.parse_events_table(EVENTS_MD)
        self.assertEqual(docs_sync.check_events_doc(events, list(events)), [])

    def test_drifted_json_is_reported(self):
        events = docs_sync.parse_events_table(EVENTS_MD)
        committed = [dict(e) for e in events if e["event"] != "deposit"]
        committed[0]["data"] = "changed"
        problems = docs_sync.check_events_doc(events, committed)
        self.assertTrue(any("missing event" in p and "bond.deposit" in p for p in problems))
        self.assertTrue(any("differs" in p and "config.paused" in p for p in problems))

    def test_removed_events_are_detected(self):
        old = docs_sync.parse_events_table(EVENTS_MD)
        new = [e for e in old if e["event"] != "unpaused"]
        self.assertEqual(docs_sync.removed_events(old, new), [("config", "unpaused")])

    def test_added_events_are_not_removals(self):
        old = docs_sync.parse_events_table(EVENTS_MD)
        new = old + [{"contract": "bond", "event": "new", "key": "k", "data": "d"}]
        self.assertEqual(docs_sync.removed_events(old, new), [])


if __name__ == "__main__":
    unittest.main()
