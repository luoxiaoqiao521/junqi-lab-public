"""Propagate truncated continuations as unknown team scores in every cluster draw."""

from score_audit import contrasts, grouped, label, legs, np


def truncated(candidate, lineup):
    values = legs(candidate,lineup)
    return sum(leg[0] == 4 for leg in values)/len(values)


def envelope(games, lineup, groups, cfg):
    # Retain midpoint outcomes for point estimates. Allow each unknown event any score in [0,100].
    # Treat repeated uses of the same unknown as independent intervals, which widens the bound.
    radius = np.array([50*(truncated(c,lineup)+truncated(root["candidates"][0],lineup))
                       for game in games for root in game["roots"] for c in root["candidates"][1:]])
    if not np.any(radius):
        return None
    x, final, y, layout = contrasts(games,lineup)
    clusters, inverse = np.unique(layout,return_inverse=True)
    result = dict(unknown_pairs=int(np.count_nonzero(radius)), intervals={}, lambda_interval=None)
    if not groups or len(clusters) <= len(groups) or not np.any(final):
        return result
    matrix = grouped(x,groups)
    used = np.flatnonzero(matrix.std(axis=0) > 1e-10)
    if not len(used):
        return result
    matrix = matrix[:,used]
    norms = np.sqrt(np.mean(matrix**2,axis=0))
    matrix /= norms
    design = np.column_stack([matrix,final,y])
    cross = np.stack([design[inverse == i].T @ design[inverse == i] for i in range(len(clusters))])
    rng = np.random.default_rng(cfg["bootstrap_seed"])
    counts = rng.multinomial(len(cross),np.full(len(cross),1/len(cross)),cfg["bootstrap_repeats"])
    grams = (counts @ cross.reshape(len(cross),-1)).reshape((-1,*cross.shape[1:]))
    use = radius > 0
    weighted = matrix[use].T*radius[use]
    final_weighted = abs(final[use])*radius[use]
    lower, upper, lower_lambda, upper_lambda = [], [], [], []
    for count, gram in zip(counts,grams):
        g, b = gram[:-2,:-2], gram[:-2,-1]
        if np.linalg.matrix_rank(g,tol=1e-10*np.linalg.norm(g,2)) != len(used) or gram[-2,-2] <= 0:
            continue
        beta = np.linalg.solve(g,b)/norms
        n = count[inverse[use]]
        beta_error = (abs(np.linalg.solve(g,weighted)) @ n)/norms
        lam = gram[-2,-1]/gram[-2,-2]
        lam_error = final_weighted @ n/gram[-2,-2]
        lam_lo, lam_hi = lam-lam_error, lam+lam_error
        lower_lambda.append(lam_lo)
        upper_lambda.append(lam_hi)
        if lam_lo <= 0 <= lam_hi:
            lower.append(np.full(len(used),-np.inf))
            upper.append(np.full(len(used),np.inf))
        else:
            ratios = np.array([(beta + db)/ll for db in (-beta_error,beta_error) for ll in (lam_lo,lam_hi)])
            lower.append(ratios.min(axis=0))
            upper.append(ratios.max(axis=0))
    if len(lower) < .95*cfg["bootstrap_repeats"]:
        return result
    alpha = cfg["alpha"]
    lo = np.quantile(lower,alpha/2,axis=0,method="inverted_cdf")
    hi = np.quantile(upper,1-alpha/2,axis=0,method="inverted_cdf")
    result["lambda_interval"] = [float(np.quantile(lower_lambda,alpha/2)),float(np.quantile(upper_lambda,1-alpha/2))]
    result["intervals"] = {label(groups[i]): [float(a),float(b)] if np.isfinite(a) and np.isfinite(b) else None
                           for i,a,b in zip(used,lo,hi)}
    return result
