"""Schedule, independently check, and summarize the sealed experiment.

'list' only prints arguments. Execute every listed command under cpu_lock.
It never chooses a sample size from wins or replaces an incomplete block.
"""
import json
import re
import sys
from build import HERE, WORK, PLAN, ROOT, digest, check_inputs
from freeze import authorize, ensure, read
from run import identify_models
from score import read_ledger, summarize

NAMES = ("double_open", "four_dark")


def commands(f, tag, stage):
    if stage == "build":
        for entry in ("arena", "bench", "controls", "package", "late"):
            yield ["build.py", entry, f"{tag}_{entry}"]
        return
    if stage == "checks":
        yield ["run.py", f"{tag}_priors", f"{tag}_package", "prepare"]
        yield ["run.py", f"{tag}_verify", f"{tag}_package", "verify"]
        for i, model in enumerate(sorted({f[k]["weights"] for k in NAMES})):
            yield ["run.py", f"{tag}_ctrl{i}", f"{tag}_controls", "24", model]
    if stage == "after":
        yield ["run.py", f"{tag}_coverage", f"{tag}_package", "coverage"]
    for i in range(0, f["pairs"] if stage == "matches" else 1, f["block"]):
        for m, key in enumerate(NAMES):
            part = f[key]
            # Alternate block order. The same four rows and first seat
            # are independently reconstructed in each mode and both legs.
            if stage == "matches" and i // f["block"] % 2:
                m = 1-m
                part = f[NAMES[m]]
            stem = f"{tag}_{m}"
            profile, scale, weight = part["profile"], str(part["scale"]), part["weights"]
            common = [str(m), profile, scale, weight]
            first = ["run.py", f"{stem}_check", f"{tag}_arena"]
            match = ["play", *common, "0"]
            if stage == "checks":
                yield [*first, "check", *common, str(f["cases"])]
                yield ["run.py", f"{stem}_late", f"{tag}_late", *common, "160"]
                bench = [f"{tag}_bench", *common, "160", str(f["matched_stride"])]
                yield ["run.py", f"{stem}_time", *bench]
                yield ["run.py", f"{stem}_serial", *bench[:-1], str(f["serial_stride"]), "serial"]
                yield ["run.py", f"{stem}_decision", *bench, "diagnostic"]
                yield ["run.py", f"{stem}_aa", first[2], *match, profile, scale, "1", "8", "4"]
            if stage == "matches":
                yield ["run.py", f"{stem}_{i:04d}", first[2], *match, "champ", "0", "2", str(i), str(f["block"])]
            if stage == "after":
                yield ["run.py", f"{stem}_redo", first[2], *match, "champ", "0", "2", "0", "2"]


def equal_game(g, other, flip=False):
    fields = ("first", "trace", "plies", "result", "reason")
    if not flip:
        fields += ("event", "pair", "team", "units", "post", "first_loss", "first_ply")
    else:
        ensure(g["units"]+other["units"] == 2 and g["team"]+other["team"] == 1, "self-play symmetry")
    ensure(all(g[k] == other[k] for k in fields), "replay mismatch")
    costs = ("n", "nodes", "contacts", "reveals", "retired", "lost", "depths", "unsupported",
             "first_unsupported", "unextended", "forecasts", "max_forecasts")
    for a, b in zip("ab", "ba" if flip else "ab"):
        ensure(all(g[a][k] == other[b][k] for k in costs), "search work drift")


class Inspector:
    def __init__(self, f, tag):
        self.f, self.tag = f, tag
        self.lib = check_inputs()
        self.panel = None
        self.ledgers = {}
        self.builds = {}
        self.programs = {}

    def load(self, command):
        _, label, tag, *args = command
        path = WORK/f"{label}.jsonl"
        log = [json.loads(x) for x in path.read_bytes().splitlines()]
        info, panel, *data, end = log
        ensure(end.get("complete") and end["records"] == len(data) and data, "incomplete stage")
        if tag not in self.builds:
            meta = read(WORK/f"{tag}.build.json")
            ensure(meta["exe"] == digest(WORK/f"{tag}.exe"), "binary drift")
            ensure(all(digest(ROOT/name) == sha for name, sha in meta["inputs"].items()),
                   "source changed after build")
            self.builds[tag] = meta
            self.programs[tag] = dict(binary=meta["exe"], compiler=meta["version"],
                                      build=digest(WORK/f"{tag}.build.json"))
        meta = self.builds[tag]
        ensure(tag == f"{self.tag}_{meta['entry']}" and info["program"] == meta["exe"] and
               info["build"] == self.programs[tag]["build"] and info["tag"] == tag, "unmatched executable")
        ensure(info["args"] == args and info["seed"] == PLAN["seed"] and info["schema"] == PLAN["schema"]
               and info["library"] == self.lib and info["plan"] == self.f["plan"] and
               info["launcher"] == self.f["scripts"]["run.py"], "wrong experiment or seed")
        ensure(info["models"] == identify_models(meta["entry"], args), "weights drift")
        if self.panel is None:
            self.panel = panel
        ensure(panel == self.panel, "rules, observation, prior or split mismatch")
        if args[0] in ("check", "play"):
            item = self.f[NAMES[int(args[1])]]
            ensure(data[0]["model"] == item["fnv"], "runtime model fingerprint")
            if args[0] == "play" and args[-3] == "2":
                ensure(info["freeze"] == authorize(meta, args, info["models"]), "unsealed run")
        self.ledgers[label] = digest(path)
        return data

    def checks(self):
        results = {}
        for command in commands(self.f, self.tag, "checks"):
            label = command[1]
            data = self.load(command)
            key = label[len(self.tag)+1:]
            r = data[-1]
            if key == "priors":
                ensure(r["priors_verified"] == 2, "aggregate prior verification")
            elif key == "verify":
                ensure([item["dark"] for item in data] == [0, 1] and min(
                    item["adapter_matches"] for item in data) >= 8, "adapter checks")
            elif key.startswith("ctrl"):
                ensure(r["checks"] == r["public_invariance"] == 24 and r["forced_routes"] > 0
                       and r["cache_parity"] == 8 and r["cache_hits"] and r["simultaneous_reveals"], "controls")
            elif key.endswith("_check"):
                ensure(r["isolation"] == self.f["cases"] and r["enemies_only"] and r["collision_prefix"]
                       and (not key.startswith("1") or r["ally_only"]), "early isolation")
            elif key.endswith("_late"):
                ensure(r["enemy"] >= 16 and r["revealed"] and r["reachable"] and r["contacts"]
                       and (not key.startswith("1") or r["partner"] >= 16), "late isolation")
            elif key.endswith(("_time", "_decision", "_serial")):
                ensure(r["workers"] == (1 if key.endswith("_serial") else PLAN["workers"]), "timing concurrency")
                ensure(r["matched"] == r["reproduced"] and 0 < r["changed"] <= r["matched"], "reference parity")
                if key.endswith("_decision"):
                    other = results[key[:2]+"time"][0]
                    ensure(all(other[x] == r[x] for x in ("matched", "changed", "depths")), "diagnostic mismatch")
                    audit = r["audit"]
                    ensure(audit["roots"] == r["matched"] and sum(audit["transition"]) == audit["different"]
                           and 0 < audit["scored"] <= audit["attacks"], "attack coverage")
                    data = [audit]
            elif key.endswith("_aa"):
                g = read_ledger(label)[3]
                ensure(len(g) == 8, "A/A coverage")
                for j in range(0, len(g), 2):
                    equal_game(g[j], g[j+1], flip=True)
                data = [dict(pairs=len(g)//2, plies=sum(r["plies"] for r in g))]
            else:
                raise ValueError("unknown check")
            results[key] = data
        return results

    def final(self):
        result = {"checks": self.checks()}
        labels = [[], []]
        first = [[], []]
        repeat = [None, None]
        for command in commands(self.f, self.tag, "matches"):
            self.load(command)
            mode = int(command[4])
            label = command[1]
            rows = read_ledger(label)[3]
            ensure(len(rows) == self.f["block"]*2, "final block fell short")
            labels[mode].append(label)
            first[mode].extend(g["first"] for g in rows[::2])
        ensure(first[0] == first[1] and len(first[0]) == self.f["pairs"], "mode schedule mismatch")
        for command in commands(self.f, self.tag, "after"):
            data = self.load(command)
            if command[-1] == "coverage":
                r = data[0]
                ensure(r["first"] == [first[0].count(i) for i in range(4)] and r["pairs"] == self.f["pairs"]
                       and 0 < r["families"] <= self.panel["families"][2], "held-out coverage")
                result["coverage"] = r
            else:
                mode = int(command[4])
                rerun = read_ledger(command[1])[3]
                ensure(len(rerun) == 4, "repeat coverage")
                base = read_ledger(labels[mode][0])[3]
                for g, h in zip(base[:4], rerun, strict=True):
                    equal_game(g, h)
                repeat[mode] = dict(games=4, plies=sum(r["plies"] for r in rerun))
        ensure(all(repeat), "missing repeat")
        result["reproduced"] = repeat
        for mode, name in enumerate(NAMES):
            s = summarize(labels[mode], True)
            ensure(s["pairs"] == self.f["pairs"] and s["games"] == self.f["pairs"]*2, "sample size")
            ensure(s["exceptions"]["fallback_calls"][0] == 0, "candidate failure")
            cap = read(HERE/"profiles.json")[self.f[name]["profile"]]["cap"]
            ensure(0 < s["timing"]["a"]["max_forecasts"] <= cap and
                   s["timing"]["b"]["max_forecasts"] == 0, "response-law budget")
            del s["config"], s["ledgers"]
            result[name] = s
        result.update(schema=self.f["schema"], design=digest(HERE/"final.json"), panel=self.panel,
                      scripts={k: digest(HERE/k) for k in ("validate.py", "test_stats.py")},
                      programs=self.programs, ledgers=self.ledgers)
        return result


def main(stage, tag):
    ensure(re.fullmatch(r"[A-Za-z0-9_-]+", tag), "invalid series prefix")
    f = {} if stage == "build" else read(HERE/"final.json")
    if stage in ("build", "checks", "matches", "after"):
        for command in commands(f, tag, stage):
            print(" ".join(command))
        return
    inspector = Inspector(f, tag)
    if stage == "preflight":
        print("verified checks", len(inspector.checks()))
        return
    ensure(stage in ("record", "verify", "replication"), "unknown verification stage")
    evidence = inspector.final()
    path = WORK/f"{tag}.results.json" if stage == "replication" else HERE/"evidence.json"
    if stage in ("record", "replication"):
        with path.open("x", encoding="ascii", newline="\n") as stream:
            json.dump(evidence, stream, indent=2)
            stream.write("\n")
    ensure(json.loads(json.dumps(evidence)) == read(path), "evidence drift")
    print("confirmed", digest(path))
    for key in NAMES:
        s = evidence[key]
        print(key, s["w_d_l_t"], s["elo"], s["elo95"], s["p"]["150"], s["ratio"])


if __name__ == "__main__":
    main(*sys.argv[1:])
