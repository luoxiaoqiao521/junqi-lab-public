"""Sequential test (SPRT) on seat-rotated paired blocks, Fishtest-style early stopping (PLAN_EFFICIENCY §2).

A block is one (profile, seed) layout family with the candidate placed in each of the four seats.
Block score = mean team score of the focal seat over its four games (win 1, draw 0.5, loss 0;
truncated counted 0.5 and reported). The test runs on paired block differences, in preregistered seed order.

Two one-sided Gaussian SPRTs with the variance estimated from the blocks seen so far:
  gain:  H0 mean=0  vs H1 mean=+delta   (accept H1 -> 'gain')
  harm:  H0 mean=0  vs H1 mean=-delta   (accept H1 -> 'harm')
Stop at 'gain' or 'harm', or at 'no-gain' once the gain test accepts H0. Otherwise 'undecided' when blocks run out.

usage: python tools/sprt.py PANEL.jsonl CONTROL_ARM CANDIDATE_ARM [--profile dark] [--delta 0.05]
"""
import argparse, json, math
from collections import defaultdict

ALPHA = BETA = 0.05
LOWER, UPPER = math.log(BETA / (1 - ALPHA)), math.log((1 - BETA) / ALPHA)
MIN_BLOCKS = 12  # no decision on a variance estimated from fewer blocks


def game_score(row):
    result, team = row['result'], row['focal'] % 2
    if result == 4:
        return 0.5, True
    return (0.5 if result == 3 else float(result == team + 1)), False


def paired_blocks(rows, control, candidate, profile=None):
    games = defaultdict(dict)
    truncated = 0
    for row in rows:
        if row.get('type') != 'end' or row['arm'] not in (control, candidate):
            continue
        if profile and row['profile'] != profile:
            continue
        score, cut = game_score(row)
        truncated += cut
        games[(row['profile'], row['seed'])].setdefault(row['arm'], {})[row['focal']] = score
    diffs = []
    for key in sorted(games):  # preregistered order: profile, then seed
        arms = games[key]
        if all(len(arms.get(a, {})) == 4 for a in (control, candidate)):
            diffs.append(sum(arms[candidate].values()) / 4 - sum(arms[control].values()) / 4)
    return diffs, truncated


def llr(diffs, mu0, mu1):
    n = len(diffs)
    mean = sum(diffs) / n
    var = max(sum((d - mean) ** 2 for d in diffs) / (n - 1), 1e-9)
    return sum((d - mu0) ** 2 - (d - mu1) ** 2 for d in diffs) / (2 * var)


def sequential(diffs, delta=0.05):
    for n in range(MIN_BLOCKS, len(diffs) + 1):
        seen = diffs[:n]
        gain, harm = llr(seen, 0, delta), llr(seen, 0, -delta)
        if gain >= UPPER:
            return 'gain', n
        if harm >= UPPER:
            return 'harm', n
        if gain <= LOWER:
            return 'no-gain', n
    return 'undecided', len(diffs)


def fixed(diffs):
    """Fixed-size verdict for comparison: mean difference and a normal 95% interval."""
    n = len(diffs)
    mean = sum(diffs) / n
    se = math.sqrt(sum((d - mean) ** 2 for d in diffs) / (n - 1) / n)
    low, high = mean - 1.96 * se, mean + 1.96 * se
    verdict = 'gain' if low > 0 else 'harm' if high < 0 else 'crosses-zero'
    return verdict, mean, low, high


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('panel')
    parser.add_argument('control')
    parser.add_argument('candidate')
    parser.add_argument('--profile')
    parser.add_argument('--delta', type=float, default=0.05)
    args = parser.parse_args()
    rows = [json.loads(line) for line in open(args.panel, encoding='utf-8')]
    diffs, truncated = paired_blocks(rows, args.control, args.candidate, args.profile)
    verdict, blocks = sequential(diffs, args.delta)
    fixed_verdict, mean, low, high = fixed(diffs)
    print(json.dumps(dict(blocks_available=len(diffs), sprt=verdict, sprt_blocks=blocks,
                          fixed=fixed_verdict, mean_pp=round(100 * mean, 2),
                          ci95_pp=[round(100 * low, 2), round(100 * high, 2)], truncated_games=truncated)))


if __name__ == '__main__':
    main()
