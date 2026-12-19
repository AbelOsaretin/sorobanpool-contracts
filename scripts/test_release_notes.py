import unittest

from release_notes import extract_notes

CHANGELOG = """# Changelog

## [Unreleased]

### Added

- Pending thing.

## [0.2.0] - 2026-01-02

### Fixed

- Two.

## [0.1.0] - 2026-01-01

### Added

- One.

## [0.0.1]

[Unreleased]: https://example.com/compare/v0.2.0...HEAD
"""


class ReleaseNotesTests(unittest.TestCase):
    def test_extracts_only_the_tagged_section(self):
        notes = extract_notes(CHANGELOG, "v0.2.0")
        self.assertEqual(notes, "### Fixed\n\n- Two.\n")

    def test_tag_without_v_prefix(self):
        self.assertIn("- One.", extract_notes(CHANGELOG, "0.1.0"))

    def test_unreleased_is_selectable(self):
        self.assertIn("Pending thing.", extract_notes(CHANGELOG, "Unreleased"))

    def test_missing_section_fails(self):
        with self.assertRaisesRegex(ValueError, r"no '## \[9.9.9\]'"):
            extract_notes(CHANGELOG, "v9.9.9")

    def test_empty_section_fails(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            extract_notes(CHANGELOG, "v0.0.1")

    def test_trailing_link_references_are_not_included(self):
        changelog = "## [1.0.0]\n\n- Done.\n\n[1.0.0]: https://example.com\n"
        self.assertEqual(extract_notes(changelog, "v1.0.0"), "- Done.\n")


if __name__ == "__main__":
    unittest.main()
