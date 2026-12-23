import json, sys, numpy as np
R = {}
for l in open(sys.argv[1]): x = json.loads(l); R.setdefault(x["name"], {})[x["opp"], x["seed"]] = np.array(x["pairs"])
base = R[sys.argv[2]]; rows = []
for n, r in R.items():
    k = [i for i in r if i in base]; d = [r[i] - base[i] for i in k]; z = np.mean([x.mean() for x in d]); se = (sum(x.var(ddof=1) / len(x) for x in d)) ** .5 / len(d)
    rows.append((z, n, se, {f"{o}": round(float(r[o, s].mean()), 3) for o, s in k}))
for z, n, se, s in sorted(rows, key=lambda x: -x[0]): print(f"{n:22s} better by {z:+.4f} +- {se:.4f}  {s}")
