import unittest

from scripts.check_release import safe_source


class SourceTests(unittest.TestCase):
    def test_generated_files_excluded(self):
        for name in (
            "binding.json",
            "config.toml",
            "backup/config.toml.before",
            "native/core.dylib",
            "tests/avatar.jpg",
            "docs/frame.png",
            "skills/not-this-skill/SKILL.md",
            "src/ipad_control/key.pem",
        ):
            self.assertFalse(safe_source(name, b"content"))
        self.assertFalse(safe_source("README.md", b"image\x00"))
        self.assertTrue(safe_source("README.md", b"Documentation"))
        self.assertTrue(safe_source("tests/test_release.py", b"print('hello')"))

    def test_no_tokens_or_local_identifiers(self):
        examples = [
            b"ghp_" + b"x" * 32,
            b"/Users/" + b"example/Desktop/path",
            b'TARGET = "' + b"f" * 24 + b'"',
            b"-----BEGIN " + b"PRIVATE KEY-----",
            b"https://demo" + b":password@example.invalid",
        ]
        for data in examples:
            self.assertFalse(safe_source("scripts/install.py", data))
