"""Durable recovery after cache loss, artifact relocation and malformed data."""

from __future__ import annotations

import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/code-discipline/scripts")
)
evidence = importlib.import_module("quality_evidence")


class CacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ledger = self.root / "counts.json"

    def recover(self, baselines):
        return evidence.Evidence(
            self.ledger, self.root, {"root": str(self.root), "baselines": baselines}
        )

    def test_cache_is_specific_to_repository(self):
        self.assertEqual(evidence.revision(self.root), "")
        self.assertFalse(self.recover({}).counts)
        previous = {
            "root": "different",
            "baselines": {"tests_scope": "commit", "tests_executed": 90},
        }
        self.assertFalse(evidence.Evidence(self.ledger, self.root, previous).counts)

    def test_restore_legacy_or_mirrored_baseline(self):
        old = self.recover({"tests_scope": "repository", "tests_executed": 45})
        self.assertEqual(
            old.previous("repository:key")["baselines"]["tests_executed"], 45
        )
        self.assertIsNone(old.previous("commit:key")["baselines"]["tests_executed"])
        new = self.recover(
            {"verified_counts": {"repository:key": 42, "commit:key": 29}}
        )
        self.assertEqual(new.previous("commit:key")["baselines"]["tests_executed"], 29)

    def test_corruption_is_visible(self):
        for broken in [[], {"commit": -1}, {"commit": True}]:
            self.ledger.write_text(json.dumps(broken))
            with self.assertRaises(ValueError):
                self.recover({})
