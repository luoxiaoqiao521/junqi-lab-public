"""Exercise the byte gate without editing the frozen fixture."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from integration import AUDIT_BASELINE, AUDIT_POLICIES, compare_audits


class DecisionAuditGate(unittest.TestCase):
    def setUp(self):
        self.baseline = AUDIT_BASELINE.read_bytes()
        self.outputs = dict(zip(AUDIT_POLICIES, self.baseline.splitlines(keepends=True)))

    def test_exact_rows_pass(self):
        self.assertEqual(compare_audits(self.baseline, self.outputs),
                         'f45e039f00f67022c622fffa3805739072af411e70a5f1ddca2e64660fa1e910')

    def test_changed_field_reports_policy_and_values(self):
        policy = 'heuristic-2-all'
        self.outputs[policy] = self.outputs[policy].replace(b'"games":60', b'"games":61')
        with self.assertRaisesRegex(AssertionError, f'{policy}: games: expected 60, got 61'):
            compare_audits(self.baseline, self.outputs)

    def test_format_only_change_fails(self):
        policy = 'flag-route'
        self.outputs[policy] = self.outputs[policy].rstrip(b'\r\n') + b'\n'
        with self.assertRaisesRegex(AssertionError, f'{policy}: JSON values match; serialized bytes differ'):
            compare_audits(self.baseline, self.outputs)


if __name__ == '__main__':
    unittest.main()
