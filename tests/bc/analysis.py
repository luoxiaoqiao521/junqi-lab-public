"""Estimate BC pilot noise and forecast formal layout-cluster precision."""

from collections import Counter, defaultdict
from math import ceil, floor, sqrt
from statistics import NormalDist, mean, variance


CLASSES = "BCDE"


def team_score(leg, actor):
    result, _ = leg
    if result in (3, 4):  # Draw or midpoint of an unknown truncated score.
        return 50
    return 100 * (result - 1 == actor % 2)


def scores(root):
    capture, alternative = zip(*root["heuristic"])
    a, b = ([team_score(leg, root["actor"]) for leg in arm] for arm in (capture, alternative))
    pair = [x-y for x, y in zip(a, b)]
    return dict(mean=mean(pair), pair_variance=variance(pair), capture_variance=variance(a),
                alternative_variance=variance(b),
                native=team_score(root["v3"][0], root["actor"])-team_score(root["v3"][1], root["actor"]),
                truncations=sum(leg[0] == 4 for arm in (capture, alternative) for leg in arm),
                native_truncations=sum(leg[0] == 4 for leg in root["v3"]))


def cluster_components(clusters, count, repeats, field):
    center = sum(row[field] for group in clusters.values() for row in group) / count
    means = [sum(row[field]-center for row in group) for group in clusters.values()]
    lengths = [len(group) for group in clusters.values()]
    total_layouts = len(clusters)
    per_layout = count / total_layouts
    denominator = (total_layouts-1) * per_layout**2
    observed = sum(residual**2 for residual in means) / denominator
    if field == "native":
        return observed, 0
    variances = [sum(row["pair_variance"] for row in group) for group in clusters.values()]
    # Centering the count-weighted ratio removes some Monte Carlo noise from the residuals.
    squared_weights = sum((n/count)**2 for n in lengths)
    centered_mc = sum(v*(1-2*n/count+squared_weights) for v, n in zip(variances, lengths)) / denominator
    predictive_mc = sum(variances) / (total_layouts * per_layout**2)
    return max(0, observed-centered_mc/repeats), predictive_mc


def class_summary(games, per_family, cfg, z):
    repeats = cfg["pilot_repeats"]
    classes = {}
    for label in CLASSES:
        clusters = {family: [root for root in roots if root["category"] == label]
                    for family, roots in per_family.items()}
        roots = [root for group in clusters.values() for root in group]
        n = len(roots)
        supported = sum(bool(group) for group in clusters.values())
        row = dict(roots=n, supporting_layouts=supported,
                   roots_per_layout=n/len(clusters), roots_per_game=n/len(games))
        classes[label] = row
        if not n:
            continue
        pair_var = mean(root["pair_variance"] for root in roots)
        row.update(mean_pp=mean(root["mean"] for root in roots), native_mean_pp=mean(root["native"] for root in roots),
                   attacked_at_origin=sum(root["attacked_at_origin"] for root in roots),
                   pair_rms_pp=sqrt(pair_var/repeats),
                   capture_rms_pp=sqrt(mean(root["capture_variance"] for root in roots)/repeats),
                   alternative_rms_pp=sqrt(mean(root["alternative_variance"] for root in roots)/repeats),
                   k_for_root_delta=ceil(z*z*pair_var/cfg["delta_pp"]**2),
                   truncations=sum(root["truncations"] for root in roots),
                   native_truncations=sum(root["native_truncations"] for root in roots))
        if supported >= 2:
            row["between_layout_pp2"], row["mc_pp2_at_k1"] = cluster_components(clusters, n, repeats, "mean")
            row["native_between_layout_pp2"], _ = cluster_components(clusters, n, repeats, "native")
    return classes


def project_precision(classes, base_seconds, repeat_seconds, cfg, z):
    repeats = cfg["pilot_repeats"]
    budget = cfg["formal_lock_seconds"] * cfg["formal_time_fraction"]
    projections = {}
    for k in cfg["formal_k_options"]:
        layouts = floor(budget/(base_seconds+k*repeat_seconds))
        projected = {}
        for label, row in classes.items():
            if "between_layout_pp2" not in row or not layouts:
                projected[label] = None
                continue
            half = z*sqrt((row["between_layout_pp2"]+row["mc_pp2_at_k1"]/k)/layouts)
            native_half = z*sqrt(row["native_between_layout_pp2"]/layouts)
            projected[label] = dict(half_pp=half, native_half_pp=native_half,
                                    with_truncation_pp=half+50*row["truncations"]/(row["roots"]*repeats),
                                    native_with_truncation_pp=native_half+50*row["native_truncations"]/row["roots"],
                                    root_rms_pp=row["pair_rms_pp"]*sqrt(repeats/k),
                                    expected_roots=row["roots_per_layout"]*layouts)
        projections[k] = dict(layouts=layouts, classes=projected)

    def worst(k):
        return max((row["with_truncation_pp"] for row in projections[k]["classes"].values() if row),
                   default=float("inf"))

    return projections, min(projections, key=worst), budget


def summarize(games, timing, cfg):
    repeats = cfg["pilot_repeats"]
    per_family = defaultdict(list)
    per_root = []
    counts = Counter(no_removing_reply=0, no_alternative=0)
    for game in games:
        roots = per_family[game["family"]]
        for root in game["roots"]:
            if root["class"] == "-":
                counts["no_removing_reply"] += 1
            elif "v3" not in root:
                counts["no_alternative"] += 1
            else:
                value = dict(scores(root), seed=game["seed"], ply=root["ply"], category=root["class"],
                             attacked_at_origin=bool(root["origin"]))
                roots.append(value)
                per_root.append(value)
    total = len(per_root)
    scanned = sum(game["big"] for game in games)
    excluded = [sum(game["excluded"][i] for game in games) for i in range(1, 5)]
    no_counter = scanned-sum(excluded)-total-sum(counts.values())
    counts.update(big_captures=scanned, audit_excluded=sum(excluded), paired=total, no_counter=no_counter)
    counts["no_legal_landing_attack"] = sum(not root["landing_any"] for game in games for root in game["roots"])
    z = NormalDist().inv_cdf((1+cfg["confidence"])/2)
    classes = class_summary(games, per_family, cfg, z)
    native = sum(root["native_seconds"] for game in games for root in game["roots"] if "v3" in root)
    heuristic = sum(root["heuristic_seconds"] for game in games for root in game["roots"] if "heuristic" in root)
    # Calibrate overhead and realized parallelism using this pilot's measured wall time.
    runner_seconds = sum(game["seconds"] for game in games)
    wall_per_layout = timing["seconds"] / len(games)
    # Budget one additional capture arm at the mean per-arm cost of the pilot.
    base_seconds = wall_per_layout * (1-heuristic/runner_seconds + 0.5*native/runner_seconds)
    repeat_seconds = wall_per_layout * 1.5*heuristic / (runner_seconds*repeats)
    projections, proposed, budget = project_precision(classes, base_seconds, repeat_seconds, cfg, z)
    return dict(counts=counts, excluded=excluded, games=len(games), layouts=len(per_family),
                roots_per_game=total/len(games), roots_per_layout=total/len(per_family),
                paired_per_game=[sum("v3" in root for root in game["roots"]) for game in games],
                paired_per_layout={family: len(roots) for family, roots in per_family.items()},
                suffix_tests=sum(game["suffix_test"] for game in games), local_seconds=timing["seconds"],
                scan_seconds=sum(game["scan_seconds"] for game in games), native_seconds=native,
                heuristic_seconds=heuristic, base_wall_seconds_per_layout=base_seconds,
                repeat_wall_seconds_per_layout=repeat_seconds, pilot_k=repeats,
                pooled_pair_rms_pp=sqrt(mean(root["pair_variance"] for root in per_root)/repeats),
                pooled_candidate_rms_pp=sqrt(mean((root["capture_variance"]+root["alternative_variance"])/2
                                                  for root in per_root)/repeats),
                classes=classes, per_root=per_root, proposed_k=proposed,
                formal_budget_seconds=budget, projections=projections)


def receipt_stats(summary):
    k = summary["proposed_k"]
    scale = summary["projections"][k]
    rows = []
    for name, item in summary["classes"].items():
        prediction = scale["classes"][name]
        precision = "不可估"
        if prediction is not None:
            native = f"{prediction['native_with_truncation_pp']:.2f}"
            if prediction["native_with_truncation_pp"] == 0:
                native += "（退化）"
            precision = (f"{prediction['with_truncation_pp']:.2f} / {native}；"
                         f"约 {prediction['expected_roots']:.0f} 根")
        between = metrics = root_k = "—"
        if "pair_rms_pp" in item:
            between = f"{item['between_layout_pp2']:.2f} / {item['native_between_layout_pp2']:.2f}" if prediction else "不可估"
            metrics = f"{item['pair_rms_pp']:.2f} / {item['capture_rms_pp']:.2f} / {item['alternative_rms_pp']:.2f}"
            root_k = str(item["k_for_root_delta"])
        rows.append(f"<tr><td>{name}</td><td>{item['roots']} / {item['supporting_layouts']}</td>"
                    f"<td>{item['roots_per_game']:.3f}</td><td>{metrics}</td><td>{between}</td>"
                    f"<td>{root_k}</td><td>{precision}</td></tr>")
    return ("<table><thead><tr><th>类</th><th>根 / 有根布局</th><th>根／局（布局）</th>"
            "<th>小试 RMS pp（配对 / 吃子 / 空格）</th><th>布局间方差 pp²（随机 / v3）</th>"
            "<th>逐根 3pp 半宽估计 K</th><th>正式半宽 pp（随机 / v3）及根数</th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table>")
