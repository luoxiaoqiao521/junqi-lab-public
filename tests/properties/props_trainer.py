"""The trainer (move_train.py in the checkout that runs it): what a batch of games teaches must be what happened in the games."""
import functools
import tempfile
from pathlib import Path

import numpy as np

from base import TRAINER, prop, random_game, source

FILE = TRAINER / "src/junqi/move_train.py"
trainer = functools.partial(source, FILE, package="junqi")


def library(folder, rng, start=(20, 110), games=8, directions=(1, -1)):
    """Mid-game starts in the format of openings.py, made from random games of both directions."""
    from junqi import transform_action
    rows = []
    while len(rows) < games:
        seed, way = int(rng.integers(1 << 30)), int(rng.choice(directions))
        from junqi import judge
        _, line = random_game(seed, direction=way, stop=int(rng.integers(*start)))
        plain = [a for a in line if a < 129 * 129]
        g, seats = judge.game_from_layouts(judge.random_layouts(seed), first=seed % 4, direction=way, allow_pass=True), []
        for a in line:
            seats.append(int(g.turn))
            g.step(a)
        if g.done or len(plain) != len(line) or len(line) < 12:
            continue
        rows.append((judge.random_layouts(seed), seed % 4, way, line, [int(transform_action(a, -s % 4)) for a, s in zip(line, seats)]))
    width = max(len(r[3]) for r in rows)
    pad = lambda k: np.array([r[k] + [-1] * (width - len(r[k])) for r in rows], np.int32)
    n = np.array([len(r[3]) for r in rows], np.int32)
    f = Path(folder) / "starts.npz"
    np.savez(f, layouts=np.array([r[0] for r in rows], np.uint8), first=np.array([r[1] for r in rows], np.uint8), direction=np.array([r[2] for r in rows], np.int8),
             limit=n, start=n - 1, window=np.array([(n - 1).min(), width], np.int32), prefix=pad(3), canonical=pad(4))
    return f


def settings(m, **changes):
    return m.Config(**dict(dict(envs=8, architecture="ataraxos", width=16, transformer_depth=1, transformer_heads=2, history_limit=4, greedy_fraction=0.0, max_plies=150,
                                length_penalty_start=80, length_penalty=.4, terminal_material=1.0, headquarters_material=0.0, quiet_draw_penalty=.5, target_kl=.1,
                                quiet_draw_penalty_basis="opponent-pieces", allow_pass=True, use_capture_counts=True, replay_start_fraction=.5, minibatch=64), **changes))


def small_net(m, config, seed):
    import torch
    torch.manual_seed(seed)
    torch.set_num_threads(1)
    network = m.move_config(config)
    network.pop("architecture")
    net = m._AtaraxosQuietDrawNet(use_pass_policy=True, **network)
    net.quiet_draw_value = torch.nn.Linear(config.width + 1, 1)
    return net


def play(m, rng, **changes):
    """One batch from the CPU sampler, half of it from mid-game starts; also the starting positions."""
    import torch
    from junqi import judge
    from junqi.agent import HumanLayoutPolicy
    with tempfile.TemporaryDirectory() as d:
        config = settings(m, replay_start_library=str(library(d, rng)), **changes)
        starts, build = [], m.midgame_games

        def spy(*a):
            games = build(*a)
            starts.extend(judge.replay(**judge.record(g)) for g in games)
            return games
        m.midgame_games = spy
        net, r = small_net(m, config, int(rng.integers(1 << 30))), np.random.default_rng(int(rng.integers(1 << 30)))
        rollout, stats = m.collect(net, config, r, torch.device("cpu"), setup=HumanLayoutPolicy(np.concatenate([judge.random_layouts(i) for i in range(12)])))
        m._load_midgame.cache_clear()
    return config, net, starts, rollout, stats


FIXED_STOP = """        reached = np.flatnonzero(active & ~capped_games & (global_features[:, 2] >= config.max_plies))
"""
OLD_STOP = """        if global_features[:, 2].max() >= config.max_plies:
          break
        reached = np.flatnonzero(active & ~capped_games & (global_features[:, 2] >= config.max_plies))
"""


@prop("one-game-ends-alone", "a game that reaches the length limit stops alone: every other game is played to its end, and draws are only real draws",
      trainer, lambda: trainer((FIXED_STOP, OLD_STOP)))
def ends_alone(m, rng):
    config, _, starts, rollout, stats = play(m, rng)
    assert stats["draws"] == stats["quiet_draws"], f"{stats['draws']} draws, only {stats['quiet_draws']} of them real"
    played = np.bincount(np.asarray(rollout.trajectories) // 4, minlength=config.envs)
    late = [int(g.ply) for g in starts]
    assert max(late) > 0 and min(late) == 0
    cut = sum(int(s + n == config.max_plies) for s, n in zip(late, played))
    assert cut == stats["length_cutoffs"] and all(s + n <= config.max_plies for s, n in zip(late, played)), f"{cut} full-length games, {stats['length_cutoffs']} counted"
    assert stats["length_cutoffs"] > 2, "no game reached the limit"


WORTH = "      seat_worth[row] = game_seat_worth(games[row], config.headquarters_material)\n"


@prop("material-from-the-start", "a game that starts in the middle starts with the pieces that are on the board, not with four full armies",
      trainer, lambda: trainer((WORTH, "      pass\n")))
def material_start(m, rng):
    from junqi import judge, rewards
    config, _, starts, rollout, _ = play(m, rng)
    traj, seen, checked = np.asarray(rollout.trajectories), set(), 0
    for row, t in enumerate(traj):
        game = int(t) // 4
        if game in seen or not starts[game].ply:
            continue
        seen.add(game)               # the first decision of each mid-game start: material as the mover's team sees it
        b, seat = judge.snapshot(starts[game])["board"], int(t) % 4
        worth = [float(rewards.four_dark_seat_worth(np.where(b[:, 0] == s, b[:, 1], -1), config.headquarters_material)) for s in range(4)]
        want = worth[seat] + worth[(seat + 2) % 4] - worth[(seat + 1) % 4] - worth[(seat + 3) % 4]
        assert int(starts[game].turn) == seat and np.isclose(rollout.material[row], want), f"material {rollout.material[row]:.0f}, on the board {want:.0f}"
        checked += want != 0
    assert checked, "no start with unequal armies"


SHORT = "              param.grad.mul_(accum / pending)\n"


@prop("short-last-group", "the last, incomplete group of minibatches makes a full step: the mean over what it has, not a share of it",
      trainer, lambda: trainer((SHORT, "              pass\n")))
def short_group(m, rng):
    import copy
    import dataclasses
    import torch
    config, net, _, rollout, _ = play(m, rng, max_plies=130, envs=4, advantage_quantile=.97)
    norms, seed = {}, int(rng.integers(1 << 30))
    for accum in (1, 2, int(rng.integers(3, 9))):
        x, one = copy.deepcopy(net), dataclasses.replace(config, minibatch=10 ** 6, grad_accum=accum)   # one minibatch: every group is a short group
        out = m.optimize(x, x, torch.optim.SGD(x.parameters(), lr=1e-3), rollout, one, np.random.default_rng(seed), m.Workers("cpu"), 1)
        norms[accum] = out["grad_norm"]
    assert np.allclose(list(norms.values()), norms[1], rtol=1e-4), f"gradient norm by group size: {norms}"


@prop("mirrored-start", "a counterclockwise game mirrored for training shows the network the same positions and moves as the recorded game",
      trainer, lambda: trainer(("  reverse = library.direction[picks] == -1\n", "  reverse = library.direction[picks] == -2\n")),
      rejects=(AssertionError, ValueError))
def mirrored_start(m, rng):
    from junqi import judge
    from junqi.agent import four_dark_policy_inputs
    with tempfile.TemporaryDirectory() as d:
        lib = m.MidgameLibrary(library(d, rng, games=6))
        n = len(lib)
        layouts, first = np.stack([judge.random_layouts(i) for i in range(n)]), np.arange(n) % 4
        prefix = m.midgame_openings(lib, np.arange(n), np.arange(n), layouts, first)
        games = m.midgame_games(layouts, first, np.arange(n), prefix, lib.limit, True)
        for i, g in enumerate(games):
            x = judge.game_from_layouts(lib.layouts[i], first=int(lib.first[i]), direction=int(lib.direction[i]), allow_pass=True)
            for a in lib.prefix[i, :lib.limit[i]]:
                x.step(int(a))
            for _ in range(12):
                if x.done or g.done:
                    break
                want, ids, physical = four_dark_policy_inputs(x, 16)
                got = g.observe(history_limit=16, canonical=True)
                for k, v in want.items():
                    assert np.array_equal(got[k], v), f"{k} differs (direction {lib.direction[i]})"
                assert np.array_equal(g.legal_actions(canonical=True), ids), "other legal moves"
                j = int(rng.integers(len(ids)))
                x.step(int(physical[j]), canonical=True)
                g.step(int(ids[j]), canonical=True)
            assert bool(x.done) == bool(g.done)
        assert (np.asarray(lib.direction) == -1).any()


DECAY = "return np.where(plies >= max_plies, -1.0, base - ramp * (base + 1.0))"


@prop("long-win-beats-draw", "however long the game, a win is worth at least a draw and a draw at least a loss", lambda: source(TRAINER / "src/junqi/rewards.py", package="junqi"),
      lambda: source(TRAINER / "src/junqi/rewards.py", (DECAY, "return np.where(plies >= max_plies, -1.0, base - 2.0 * ramp * (outcome == 1))"), package="junqi"))
def order_of_results(m, rng):
    for _ in range(200):
        start = int(rng.integers(100, 700))
        end, plies = start + int(rng.integers(50, 400)), np.sort(rng.integers(1, 1100, size=50))
        fixed, quiet = float(rng.choice([0, rng.uniform(.1, .6)])), rng.random(50).astype(np.float32)
        win, draw, loss = (m.four_dark_terminal_reward(np.full(50, o, np.float32), quiet * (o == 0), .5, plies=plies, length_penalty_start=start, max_plies=end, length_penalty=fixed)
                           for o in (1, 0, -1))
        assert (win >= draw - 1e-6).all() and (draw >= loss - 1e-6).all(), "a late win is worth less than a draw"
        if fixed:
            assert np.allclose(win - loss, 2), "the length penalty changes what winning is worth"
        assert (np.diff(win) <= 1e-6).all(), "waiting raises the reward"
