"""Synthetic match ledgers only. No model, deployment library or match data needed."""
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import report


def games(*units):
    return [{"units": u} for u in units]


class Statistics(unittest.TestCase):
    def test_wdl_and_se(self):
        s = report.summary(games(2, 0, 1, 2))
        self.assertEqual(s["w_d_l"], [2, 1, 1])
        self.assertEqual(s["games"], 4)
        self.assertEqual(s["score"], .625)
        self.assertEqual(s["draw_rate"], .25)
        self.assertAlmostEqual(s["se"], math.sqrt(.6875 / 12))

    def test_pairs_and_truncation(self):
        rows = [dict(pair=i // 2, swap=i % 2, units=u, result=r) for i, (u, r) in enumerate(
            [(2, 1), (2, 2), (0, 2), (1, 4)])]
        s = report.summary(rows)
        self.assertEqual(s["w_d_l"], [2, 0, 1])
        self.assertEqual(s["truncated"], 1)
        self.assertEqual(s["draw_rate"], 0)
        self.assertEqual(s["score"], .625)
        self.assertEqual(s["pair_se"], .375)
        for broken in (rows[:-1], rows + rows, [*rows[:-1], dict(rows[-1], units=2)], [*rows, {"units": 1}]):
            with self.assertRaises(ValueError):
                report.summary(broken)

    def test_all_draws(self):
        s = report.summary(games(1, 1))
        self.assertEqual((s["score"], s["se"], s["draw_rate"]), (.5, 0, 1))
        self.assertEqual(report.shrunk(.9, 0, 0), .5)

    def test_invalid(self):
        for bad in ([], [{}], games(1), games(None, 1), games(1, True), games(-1, 0), games(3, 0)):
            with self.assertRaises(ValueError):
                report.summary(bad)
        for bad in ([], [{"score": .5, "games": 4}],
                    [{"score": value, "games": 4} for value in (.5, math.nan)],
                    [{"score": .6, "games": 0}] * 2):
            with self.assertRaises(ValueError):
                report.spread(bad)

    def test_shrinkage(self):
        registry = [dict(games=100, score=x) for x in (.4, .6)]
        tau2 = report.spread(registry)
        self.assertAlmostEqual(tau2, .02 - .0024)
        self.assertAlmostEqual(report.shrunk(.6, .1, tau2), .5 + .1 * .0176 / .0276)
        self.assertAlmostEqual(report.shrunk(.4, .1, tau2), .5 - .1 * .0176 / .0276)
        self.assertEqual(report.spread([dict(games=400, score=x) for x in (.49, .51)]), 0)
        self.assertEqual(report.shrunk(.65, .025, 0), .5)

    def test_unfinished_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "partial.jsonl"
            path.write_text("\n".join(map(json.dumps, games(2, 1))) + '\n{"units":', encoding="utf-8")
            with self.assertRaises(ValueError):
                report.read_ledger(path)


FLAGS = [
    "--drop-limit", ".05", "--slope-min", "46", "--slope-points", "3",
    "--progress-span", "3", "--progress-games", "1600", "--prediction-fraction", "1/3",
    "--floor-elo", "30", "--progress-streak", "2", "--cusum-min", "3",
    "--cusum-reference", "first", "--cusum-k", ".012", "--cusum-h", ".10",
]


class Tripwires(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.registry = self.root / "registry.json"
        self.registry.write_text(json.dumps({"screens": [dict(score=x, games=400) for x in (.49, .51)]}))
        self.history = self.root / "history.json"
        self.options = report.arguments(["--registry", str(self.registry), "--history", str(self.history), *FLAGS])

    def ledger(self, wins, n=100):
        path = self.root / f"private-{wins}-{n}.jsonl"
        path.write_text('{"units":2}\n' * wins + '{"units":0}\n' * (n - wins))
        return path.name

    def daily(self, generations, curves=None):
        self.history.write_text(json.dumps(dict(generations=generations, curves=curves or {})))
        return report.daily(self.options)

    def test_drop_requires_win_and_strict_boundary(self):
        past = dict(generation=0, anchors={"hv1": self.ledger(55), "hv3": self.ledger(56)})
        now = dict(generation=1, anchors={"hv1": self.ledger(50), "hv3": self.ledger(50)})
        for wins, expected in [(None, "undetermined"), (50, "clear"), (49, "clear"), (51, "triggered")]:
            if wins:
                now["predecessor"] = self.ledger(wins)
            anchors = self.daily([past, now])["anchors"]
            self.assertEqual(anchors["hv3"]["drop"]["status"], expected)
            self.assertEqual(anchors["hv1"]["drop"]["status"], "clear" if wins else "undetermined")
            self.assertEqual(anchors["hv3_reduced"]["drop"]["status"], "undetermined")

    def test_cusum_downward_resets_and_reference(self):
        history = [dict(generation=i, anchors={"hv1": self.ledger(x)}) for i, x in enumerate([60, 50, 65, 53, 52])]
        def signal(n):
            return self.daily(history[:n])["anchors"]["hv1"]["cusum"]
        self.assertEqual(signal(2)["status"], "undetermined")
        self.assertAlmostEqual(signal(3)["value"], .026)
        self.assertEqual(signal(4)["status"], "clear")
        self.assertAlmostEqual(signal(5)["value"], .152)
        self.assertEqual(signal(5)["status"], "triggered")
        self.options.cusum_reference = "mean3"
        self.assertAlmostEqual(signal(5)["reference"], (60 + 50 + 65) / 300)
        self.assertEqual(signal(5)["status"], "clear")

    def test_late_anchor_and_missing_latest(self):
        rows = [dict(generation=0)]
        rows.extend(dict(generation=i, anchors={"hv3_reduced": self.ledger(x)})
                    for i, x in enumerate([60, 50, 50], 1))
        reduced = self.daily(rows)["anchors"]["hv3_reduced"]
        self.assertEqual(reduced["cusum"]["status"], "triggered")
        self.assertEqual(reduced["latest"]["w_d_l"], [50, 0, 50])
        rows.append(dict(generation=4))
        self.assertEqual(self.daily(rows)["anchors"]["hv3_reduced"]["cusum"]["status"], "undetermined")

    def test_slope_uses_log_compute_and_fixed_anchor(self):
        points = [dict(compute=2 ** i, ledger=self.ledger(w)) for i, w in enumerate([50, 52, 55])]
        def slope(p):
            return self.daily([], {"hv3": p})["anchors"]["hv3"]["slope"]
        self.assertEqual(slope(points[:2])["status"], "undetermined")
        self.assertEqual(slope(points)["status"], "triggered")
        self.assertAlmostEqual(slope(points)["elo_per_doubling"], 200 * math.log10(55 / 45))
        points[-1]["ledger"] = self.ledger(70)
        self.assertEqual(slope(points)["status"], "clear")
        points[-1]["compute"] = 2.1
        self.assertEqual(slope(points)["status"], "undetermined")

    def test_progress_needs_two_windows_and_1600_games(self):
        history = [dict(generation=i) for i in range(5)]
        for i in (3, 4):
            history[i]["progress"] = dict(against=i - 3, ledger=self.ledger(850, 1600), prediction_elo=None)
        self.assertEqual(self.daily(history[:4])["progress"]["status"], "undetermined")
        self.assertEqual(self.daily(history)["progress"]["status"], "triggered")
        history[4]["progress"]["prediction_elo"] = 45
        progress = self.daily(history)["progress"]
        self.assertEqual(progress["status"], "clear")
        self.assertEqual([w["threshold"] for w in progress["windows"]], [30, 15])
        history[4]["progress"]["ledger"] = self.ledger(400, 1599)
        self.assertEqual(self.daily(history)["progress"]["status"], "undetermined")

    def test_thresholds_and_invalid_history(self):
        self.assertFalse(report.below(46., 46.))
        self.assertTrue(report.below(45.99, 46.))
        self.assertEqual(report.cusum([.6, .538, .538], self.options)["status"], "triggered")
        self.assertEqual(report.cusum([.6, .538, .539], self.options)["status"], "clear")
        history = [dict(generation=i, progress=dict(ledger=self.ledger(800, 1600),
                                                    prediction_elo=0, against=i - 3)) for i in [3, 4]]
        self.assertEqual(self.daily(history)["progress"]["status"], "clear")
        history[-1]["progress"]["against"] = 2
        with self.assertRaises(ValueError):
            self.daily(history)
        for bad in ([dict(generation=1), dict(generation=3)], [dict(generation=0, anchors={"other": ""})]):
            with self.assertRaises(ValueError):
                self.daily(bad)
        with self.assertRaises(ValueError):
            self.daily([], {"hv1": [dict(compute=0, ledger=self.ledger(50))]})

    def test_cli_keeps_paths_private_and_screens_separate(self):
        self.daily([])
        paths = [self.root / self.ledger(x) for x in (60, 40)]
        command = [sys.executable, report.__file__, "--registry", self.registry, "--history", self.history,
                   *FLAGS, *paths]
        run = subprocess.run(command, capture_output=True, text=True, check=True)
        result = json.loads(run.stdout)
        self.assertEqual([s["score"] for s in result["screens"]], [.60, .40])
        self.assertEqual([s["shrunk_score"] for s in result["screens"]], [.5, .5])
        self.assertEqual(result["progress"]["status"], "undetermined")
        self.assertNotIn("private-", run.stdout + run.stderr)
        bad = subprocess.run([*command, "private-unavailable"], capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertFalse(bad.stdout)
        self.assertNotIn("private-", bad.stderr)


if __name__ == "__main__":
    unittest.main()
