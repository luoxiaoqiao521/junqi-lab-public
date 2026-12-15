"""Cheap tests for the paired ledger, truncation bookkeeping and null tests."""
from copy import deepcopy
from itertools import product
import json
from math import comb
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch
import numpy as np
import score
from validate import commands


class Inference(TestCase):
    def test_swap_distribution(self):
        for bins in ([4, 3, 2, 1, 2], [2, 2], [0, 1, 0], [4]*9, [4, 0, 3, 2, 3]):
            differences = [v-2 for v in bins]
            null = [sum(s*v for s, v in zip(signs, differences)) for signs in product((-1, 1), repeat=len(bins))]
            p = sum(x >= sum(differences) for x in null)/len(null)
            self.assertEqual(score.sign_flip(bins), p)

    def test_bounded_null(self):
        for null in (.5, .703385, .8):
            n = 60
            values = [(score.bounded_p(np.array([1.] * k + [0.] * (n-k)), null),
                       comb(n, k)*null**k*(1-null)**(n-k)) for k in range(n+1)]
            for alpha in (.01, .025, .05, .1):
                self.assertLessEqual(sum(w for p, w in values if p <= alpha), alpha+1e-12)
        self.assertEqual(score.bounded_p(np.full(20, .5), .5), 1)
        self.assertLess(score.bounded_p(np.ones(40), .5), .001)
        self.assertEqual(score.elo(.5), 0.)
        self.assertEqual(score.elo(1/(1+10**(-150/400))), 150.)

    def test_lower_limit(self):
        for sample in (np.array([.25, .5, 1., 1.]*35), np.ones(45), np.full(50, .5)):
            lo = score.lower_score(sample)
            self.assertLess(lo, sample.mean())
            self.assertAlmostEqual(score.bounded_p(sample, lo), .025, places=9)
        self.assertEqual(score.lower_score(np.zeros(40)), 0.)
        self.assertGreater(score.lower_score(np.ones(30)), .7)

    def test_pair_not_game(self):
        def rows(label):
            # Every deal splits 1-1. Correct paired uncertainty is zero
            # even though every individual result is decisive.
            block = []
            for index in range(8):
                for team in range(2):
                    w = dict(us=[1000], n=1, prefix_ms=.25, contacts=0, nodes=1,
                             lost=0, retired=0, reveals=0)
                    block.append(dict(event=2*index+team, pair=index, team=team, first=0, plies=2,
                                      units=team*2, result=2, reason=1, first_loss=-1, a=w, b=w))
            return (dict(program="test", args=["play", "0", "8"], library="test"),
                    {}, {}, block, 0., label)

        with patch.object(score, "read_ledger", rows):
            report = score.summarize(["block"])
            self.assertEqual(report["score95"], [.5, .5])
            self.assertEqual(report["timing"]["a"]["mean_ms"], 1.25)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                score.summarize(["block", "block"])

    def test_frozen_blocks(self):
        candidate = dict(profile="soft", scale=110, weights="model", models={"model": "sha"}, fnv="123")
        frozen = dict(pairs=16, block=8, plan="plan", scripts={"run.py": "run"}, double_open=candidate)
        meta = dict(args="play 0 soft 110 model 0 champ 0 2 0 8".split(), freeze="seal",
                    plan="plan", launcher="run", models={"model": "sha"})
        player = {"model": "123"}
        score.check_sealed(meta, player, 16, frozen, "seal")
        for key, value in [("freeze", None), ("models", {"model": "other"}), ("plan", "stale")]:
            with self.assertRaises(ValueError):
                score.check_sealed(dict(meta, **{key: value}), player, 16, frozen, "seal")
        for arg, value in [(6, "soft"), (8, "1"), (9, "1"), (9, "16"), (10, "7")]:
            changed = deepcopy(meta)
            changed["args"][arg] = value
            with self.assertRaises(ValueError):
                score.check_sealed(changed, player, 16, frozen, "seal")
        with self.assertRaisesRegex(ValueError, "partial"):
            score.check_sealed(meta, player, 14, frozen, "seal")
        with self.assertRaisesRegex(ValueError, "wrong candidate"):
            score.check_sealed(meta, {"model": "0"}, 16, frozen, "seal")

    def test_full_means_all_blocks(self):
        candidate = dict(profile="soft", scale=110, weights="m", models={"m": "sha"}, fnv="123")
        frozen = dict(first=0, pairs=16, block=8, split=2, target_elo=150, per_mode_alpha_ppm=25000,
                      resamples=score.PLAN["bootstrap"], plan="plan", scripts={"run.py": "run", "score.py": "seal"},
                      double_open=candidate)
        meta = dict(args="play 0 soft 110 m 0 champ 0 2 0 8".split(), freeze="seal", program="exe",
                    plan="plan", launcher="run", models={"m": "sha"}, library="lib")
        sample = meta, {}, {"model": "123"}, [{"event": i} for i in range(16)], 0., "ok"
        with patch.object(Path, "read_bytes", return_value=json.dumps(frozen).encode()), \
                patch.object(score, "digest", return_value="seal"), \
                patch.object(score, "read_ledger", return_value=sample):
            with self.assertRaisesRegex(ValueError, "incomplete frozen sample"):
                score.summarize(["first"], True)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                score.summarize(["first", "copy"], True)

    def test_intervention_fields(self):
        self.assertTrue(score.intervened(dict(a={}, b={"unextended": 1})))
        self.assertTrue(score.intervened(dict(a={"unsupported": 1}, b={})))
        self.assertFalse(score.intervened(dict(a={}, b={})))

    def test_matched_schedule(self):
        variant = dict(profile="profile", weights="weight", scale=110)
        f = dict(pairs=448, block=64, double_open=variant, four_dark=variant)
        games = list(commands(f, "fixture", "matches"))
        self.assertEqual(len({c[1] for c in games}), 14)
        for i in range(7):
            first, second = games[2*i:2*i+2]
            self.assertEqual([first[4], second[4]], [str(i%2), str(1-i%2)])
            for command in [first, second]:
                self.assertEqual(command[-5:], ["champ", "0", "2", str(64*i), "64"])
        repeat = list(commands(f, "fixture", "after"))
        self.assertEqual([r[-3:] for r in repeat[1:]], [["2", "0", "2"]]*2)
        self.assertFalse(set(c[1] for c in games).intersection(c[1] for c in repeat))

    def test_development_contrast(self):
        meta = dict(plan="p", seed=1, library="l", program="x",
                    args="play 1 soft 110 m 0 champ 0 1 0 2".split())
        def block(name):
            rows = [dict(event=i, first=int(name == "other"), units=int(name == "left")) for i in range(4)]
            return meta, {}, {}, rows, 0., "hash"
        with patch.object(score, "read_ledger", block):
            result = score.contrast("left", "right")
            self.assertEqual(result["interval"], [.5, .5])
            self.assertEqual(result["better_same_worse"], [2, 0, 0])
            with self.assertRaisesRegex(ValueError, "different deals"):
                score.contrast("left", "other")

    def test_fail_closed(self):
        with patch.object(Path, "read_bytes", return_value=json.dumps({"unfinished": 1}).encode()):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                score.read_ledger("bad")


if __name__ == "__main__":
    main()
