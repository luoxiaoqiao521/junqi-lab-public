"""One-look player with library knowledge. Every seat keeps only what it has seen itself. For each other seat: which library formations still fit, and from them the chance of every kind for every
hidden living piece. That goes into the network as extra input; the network also learns to guess the kinds itself (kind head) and its last guess weighs the formations at the next look."""
import json, os, numpy as np, torch, torch.nn as nn, torch.nn.functional as Fn
from rounds import LIB, NETS, F
from fast import _board
from junqi import CELLS, SEATS, board, judge
from junqi.agent import CheckpointPolicy, four_dark_model_cells, select_rows, tensor_observation
TRAIN = np.unique(np.array(json.load(open(F + "human-train.json", encoding="utf-8"))["layouts"], np.uint8), axis=0); HELD = np.unique(np.array(json.load(open(F + "human-eval-clean.json", encoding="utf-8"))["layouts"], np.uint8), axis=0)
DEP = np.asarray(board()["deployment_cells"]).astype(int); PERM = np.array([four_dark_model_cells(q, 1) for q in range(4)]); INV = np.argsort(PERM, 1); NC = CELLS * CELLS
BANK = TRAIN if os.environ.get("BANK") == "train" else LIB      # what the player believes the library is
def soft(lg, pad): x = np.where(pad >= 0, np.asarray(lg, np.float64), -np.inf); x -= x.max(1, keepdims=True); p = np.exp(x); return p / p.sum(1, keepdims=True)
def worth(v): v = np.asarray(v, np.float64); p = np.exp(v - v.max(1, keepdims=True)); p /= p.sum(1, keepdims=True); return p[:, 2] - p[:, 0]

def result(a, d): return 3 if 10 in (a, d) else (1 if a == 0 else 2) if d == 9 else 1 if d == 11 or a > d else 3 if a == d else 2      # 1 attacker stays, 2 defender stays, 3 both gone
AS_ATT = np.array([[sum(1 << d for d in range(12) if result(a, d) == r) for r in range(4)] for a in range(12)], np.uint16)      # my attacker a, outcome -> kinds the defender can be
AS_DEF = np.array([[sum(1 << a for a in (*range(9), 10) if result(a, d) == r) for r in range(4)] for d in range(12)], np.uint16)  # my defender d, outcome -> kinds the attacker can be
def _tables():
    A, D = np.zeros((4, 4096), np.uint16), np.zeros((4, 4096), np.uint16)
    for k in range(12): bit = (np.arange(4096) >> k & 1).astype(bool); A[:, bit] |= AS_DEF[k][:, None]; D[:, bit] |= AS_ATT[k][:, None]
    return A, D                                                                                                                                  # A[outcome][kinds the defender can be] = kinds the attacker can be; D the other way
CAN_ATT, CAN_DEF = _tables()
class Env:
    """a batch of games with, per seat, its own record of what the other pieces can be"""
    def __init__(self, layouts, first):
        self.b, self.first, self.L = judge.batch_from_games([judge.game_from_layouts(x, first=int(f), direction=1, allow_pass=True) for x, f in zip(layouts, first)]), np.asarray(first), np.asarray(layouts, np.int64)
        n = len(first); self.ids = np.full((n, CELLS), -1, np.int16); [self.ids.__setitem__((slice(None), DEP[q]), 25 * q + np.arange(25)) for q in range(4)]; self.dom = np.full((n, 4, 100), 0xFFF, np.uint16); self.last = np.full((n, 2), -1); self.flag = np.zeros((n, 4), bool); self.war = np.full((n, 110, 3), -1, np.int16); self.nw = np.zeros(n, int); [self.dom.__setitem__((slice(None), v, slice(25 * v, 25 * v + 25)), (1 << self.L[:, v]).astype(np.uint16)) for v in range(4)]; self.fact = self.dom.copy(); self.guess = np.zeros((n, 4, 3, 25, 12), np.float16)
    def fork(self, rows):
        e = object.__new__(Env); e.b = judge.fork(self.b, np.asarray(rows)); [setattr(e, k, getattr(self, k)[rows]) for k in ("first", "L", "ids", "dom", "last", "flag", "war", "nw", "fact", "guess")]; return e
    def state(self): g = self.b.observe(history_limit=0)["global"]; return g[:, 4] != 0, g[:, 5]
    def see(self):
        self.obs = o = self.b.observe(history_limit=256, canonical=True); self.legal = self.b.legal_actions(canonical=True); self.over = o["global"][:, 4] != 0; self.seat = q = ((self.first - o["global"][:, 11]) % SEATS).astype(int); on = np.flatnonzero(~self.over); r = on[:, None]
        own = o["cells"][r, PERM[q[on]], 1].astype(int); own = np.where(own >= 0, (own + q[on][:, None]) % 4, -1); I = self.ids[on]; s, d = self.last[on].T; m = np.flatnonzero(s >= 0); x, y = I[m, s[m]].copy(), I[m, d[m]].copy(); w = own[m, d[m]]
        I[m, s[m]] = -1; I[m, d[m]] = np.where((x >= 0) & (w == x // 25), x, np.where((y >= 0) & (w == y // 25), y, -1)); I[own < 0] = -1; self.ids[on] = I; k, c = np.nonzero(I >= 0); assert (own[k, c] == I[k, c] // 25).all(), "piece tracking"
        f = m[(x >= 0) & (y >= 0)]; z = (x >= 0) & (y >= 0); x, y, w = x[z].astype(int), y[z].astype(int), w[z]; G = on[f]                          # battles: what the fallen pieces tell
        if len(f):
            out = np.where(w == x // 25, 1, np.where(w == y // 25, 2, 3)); A, B = x // 25, y // 25; gone = (own[f] >= 0); there = lambda s: (np.where(gone, own[f], -1) == s[:, None]).any(1); sure = there(A) & there(B)          # a seat that left the game at this move: its pieces vanish, no conclusion
            G, x, y, out, A, B, f = [v[sure] for v in (G, x, y, out, A, B, f)]; self.war[G, self.nw[G]] = np.stack((x, y, out), 1); self.nw[G] += 1
            pub = o["cells"][on[f][:, None], PERM[q[on[f]]], 3] == 11
            for p, S, dead in ((x, A, out != 1), (y, B, out != 2)):                                                                              # the flag is shown exactly when the marshal falls
                shown = (pub & (own[f] == S[:, None])).any(1); new = dead & shown & ~self.flag[G, S]; old = dead & ~shown
                for v in range(4):
                    for Z in (self.dom, self.fact): Z[G[new], v, p[new]] &= 1 << 8; Z[G[old], v, p[old]] &= 0xFFF & ~(1 << 8)
                self.flag[G, S] |= shown
        for Z in (self.dom, self.fact): Z[on[k], q[on[k]], I[k, c]] &= o["piece_support"][on[k], PERM[q[on[k]], c]]; self.chain(Z, on, q[on])
        return on
    def chain(self, Z, on, q):
        """the winner outranks the loser, for every battle seen so far, forwards and backwards"""
        top = int(self.nw[on].max()) if len(on) else 0
        for j in (*range(top), *range(top - 2, -1, -1)):
            r = np.flatnonzero(self.nw[on] > j); g, v = on[r], q[r]; x, y, out = self.war[g, j].T.astype(int); a, d = Z[g, v, x], Z[g, v, y]; a = a & CAN_ATT[out, d]; Z[g, v, x] = a; Z[g, v, y] = d & CAN_DEF[out, a]
    def learned(self, rows, U):
        """U [n,75]: kinds left after library matching (0 = no conclusion); kept for the next look"""
        q = self.seat[rows]; o = (q[:, None] + np.arange(1, 4)) % 4; p = (o[:, :, None] * 25 + np.arange(25)).reshape(len(rows), 75); d = self.dom[rows[:, None], q[:, None], p]; z = d & U.astype(np.uint16); self.dom[rows[:, None], q[:, None], p] = np.where(z > 0, z, d); b = rows[(U == 0).any(1)]      # no formation fits a seat: some conclusion was wrong, go back to the facts
        if len(b): self.dom[b, self.seat[b]] = self.fact[b, self.seat[b]]
    def play(self, on, a):
        """a: canonical move of every active row"""
        m = np.full(len(self.first), -1, np.int32); m[on] = a; q = self.seat[on]; mv = a < NC; self.last[:] = -1; self.last[on[mv], 0] = INV[q[mv], a[mv] // CELLS]; self.last[on[mv], 1] = INV[q[mv], a[mv] % CELLS]; self.b.step(m, canonical=True)
    def others(self, rows):
        """what the seat to move knows about the other three: domains [n,3,25] in the order next, partner, previous, and where each hidden living piece stands in its view"""
        q = self.seat[rows]; o = (q[:, None] + np.arange(1, 4)) % 4; D = self.dom[rows, q].reshape(-1, 4, 25)[np.arange(len(rows))[:, None], o]; at = np.full((len(rows), CELLS), -1, np.int64); r = np.arange(len(rows))[:, None]; p = self.ids[rows].astype(int); rel = (p // 25 - q[:, None]) % 4; at[r, PERM[q]] = np.where((p >= 0) & (rel > 0), (rel - 1) * 25 + p % 25, -1); return D, at
    def truth(self, rows, at): q = self.seat[rows]; o = (q[:, None] + np.arange(1, 4)) % 4; T = self.L[rows[:, None], o].reshape(len(rows), 75); return np.where(at >= 0, np.take_along_axis(T, np.maximum(at, 0), 1), -1).astype(np.int8)

class Plain:
    def __init__(self, path, dev): self.p = CheckpointPolicy(NETS.get(path, path), dev, True, temperature=0.0, precision="bf16" if dev == "cuda" else "fp32")
    def look(self, e, rows): o, i, f = select_rows(e.obs, *e.legal, rows); return self.p.predict(o, i, f)

class Lib(nn.Module):
    """a move network plus library input and kind head"""
    def __init__(self, path, dev, use_guess=None):
        super().__init__(); path = NETS.get(path, path); x = torch.load(path, map_location="cpu", weights_only=False).get("lib"); p = CheckpointPolicy(path, dev, True, temperature=0.0, precision="bf16" if dev == "cuda" else "fp32"); self.net, self.dev, self.cap = p.model, dev, p.requires_capture_counts
        self.inp, self.kind = nn.Linear(13, 384, bias=False).to(dev), nn.Linear(384, 12).to(dev); nn.init.zeros_(self.inp.weight); nn.init.zeros_(self.kind.weight); nn.init.zeros_(self.kind.bias)
        if x: self.inp.load_state_dict(x["inp"]); self.kind.load_state_dict(x["kind"])
        self.mode = "all"; self.tau = 1e-7; self.sure = .98; self.register_buffer("habit", (Fn.one_hot(torch.as_tensor(TRAIN, dtype=torch.long), 12).float().mean(0) * .97 + .03 / 12).to(dev), persistent=False); self.w = float((x or {}).get("w", 0)) if use_guess is None else use_guess; self.register_buffer("bank", Fn.one_hot(torch.as_tensor(BANK, dtype=torch.long), 12).reshape(len(BANK), 300).float().to(dev), persistent=False); self.register_buffer("bit", (1 << torch.arange(12)).to(dev), persistent=False)
    def match(self, D, guess=None):
        """domains [n,3,25] -> chance of each kind [n,3,25,12], log share of formations left [n,3,1]; no fit: even chances over the rule candidates"""
        n = len(D); ok = ((D.long()[..., None] & self.bit) != 0).float().reshape(n * 3, 300); left = ((1 - ok) @ self.bank.T) < .5; none = ~left.any(1); skip = torch.zeros_like(none)
        if self.mode != "all":                                       # the partner plays our library; an enemy may be a stranger. mate: enemies by facts only. doubt: the library counts for an enemy only when it is nearly sure (rule of doubt.py)
            foe = torch.arange(3 * n, device=D.device) % 3 != 1; skip = foe
            if self.mode == "doubt": lp = (ok.reshape(-1, 25, 12) * self.habit).sum(2).clamp_min(1e-6).log().sum(1); z = 1.023 + .332 * (left.sum(1).clamp_min(1).float() / left.shape[1]).log() - .301 * lp + .093 * 4.6; skip = foe & ~none & (torch.sigmoid(z) < self.sure)
            none = none | skip
        s = torch.zeros_like(left, dtype=torch.float32) if guess is None else self.w * (guess.reshape(n * 3, 300).float() @ self.bank.T)
        w = torch.softmax(s.masked_fill(~left & ~none[:, None], -1e9), 1); m = torch.where(none[:, None], ok / ok.reshape(-1, 25, 12).sum(2).clamp_min(1).repeat_interleave(12, 1), w @ self.bank); U = ((left.float() @ self.bank > .5).reshape(n, 75, 12).long() * self.bit).sum(2); self.union = torch.where(skip.reshape(n, 3).repeat_interleave(25, 1), 0xFFF, torch.where(none.reshape(n, 3).repeat_interleave(25, 1), 0, U)); return m.reshape(n, 3, 25, 12), (left.sum(1).clamp_min(1).float().log() / 9.5).reshape(n, 3, 1), none.reshape(n, 3)
    def forward(self, x, legal, D, at, guess=None):
        net = self.net
        with torch.no_grad():
            m, left, none = self.match(D, guess); n = len(D); z = torch.cat((m, left[..., None].expand(-1, -1, 25, 1)), 3).reshape(n, 75, 13); live = at >= 0; i = at.clamp_min(0)[..., None].expand(-1, -1, 13); c = z.gather(1, i) * live[..., None]
            cut = ((c[..., :12] > self.tau).long() * self.bit).sum(2); sup = x["piece_support"].long(); y = sup & cut; x = dict(x, piece_support=torch.where(live & (y > 0), y, sup).to(x["piece_support"].dtype))
        s = x["global"]; dt = net.cell_projection.weight.dtype; g = torch.cat((s[:, 2:4].float() / net.phase_scale, s[:, 6:10], Fn.one_hot(s[:, 11].long(), 4)), -1); v = net.value_token_projection(g.to(dt)) + net.pass_policy(x["pass_history"], x["pass_remaining"], dt)
        t = net.cell_projection(net._board_features(x["cells"], x["history"], x["piece_support"]).to(dt)) + self.inp(c.to(dt))
        if net.use_capture_counts: t = t + net.capture_count_projection(x["capture_counts"].unsqueeze(-1).to(dt))
        t = net._encode_tokens(t, v); cells = t[:, 1:]; ids = legal.clamp_min(0); ps = legal == NC; ids = ids.masked_fill(ps, 0); lg = (net.query(cells) @ net.key(cells).transpose(-2, -1)).flatten(1).gather(1, ids) / 384 ** .5; lg = lg.masked_fill(legal < 0, -torch.inf)
        from junqi.networks import _score_pass
        lg = _score_pass(lg, ps, x["pass_remaining"], net.pass_policy, t[:, 0]); return lg, net.outcome(t[:, 0]), self.kind(cells), sup
    def tensors(self, o, pad, D, at): d = self.dev; return tensor_observation(o, torch.device(d), include_capture_counts=self.cap), torch.as_tensor(pad, device=d).long(), torch.as_tensor(D.astype(np.int32), device=d), torch.as_tensor(at, device=d)
    @torch.inference_mode()
    def look(self, e, rows):
        from junqi.agent import pad_legal
        o, i, f = select_rows(e.obs, *e.legal, rows); pad = pad_legal(i, f); D, at = e.others(rows); q = e.seat[rows]; G = torch.as_tensor(e.guess[rows, q], device=self.dev) if self.w else None
        with torch.autocast(device_type="cuda", dtype=torch.bfloat16, enabled=self.dev == "cuda"): lg, v, k, sup = self(*self.tensors(o, pad, D, at), guess=G)
        e.learned(rows, self.union.cpu().numpy())
        if self.w:
            allow = (sup[..., None] & self.bit) != 0; k = torch.log_softmax(k.float().masked_fill(~allow, -1e4), 2).clamp_min(-7.).cpu().numpy().astype(np.float16); r, c = np.nonzero(at >= 0); e.guess[rows[r], q[r], at[r, c] // 25, at[r, c] % 25] = k[r, c]
        return pad, lg.float().cpu().numpy(), v.float().cpu().numpy()
    def save(self, path, w):
        T = torch.load(NETS["n1223"], map_location="cpu", weights_only=False); M = self.net.state_dict()
        for part in ("model", "pass_policy"): T[part] = {k: M.pop(k).detach().cpu().to(v.dtype) for k, v in T[part].items()}
        assert not M, list(M); T["lib"] = dict(inp={k: v.detach().cpu() for k, v in self.inp.state_dict().items()}, kind={k: v.detach().cpu() for k, v in self.kind.state_dict().items()}, w=w); torch.save(T, path)

def player(spec, dev):
    """...+lib@W_TAU : weigh the formations by the network's own last guess (weight W) and drop kinds less likely than TAU"""
    if "@" in spec: spec, x = spec.split("@"); p = player(spec, dev); p.w, p.tau = map(float, x.split("_")); return p
    for tail, mode in (("+lib", "all"), ("+mate", "mate"), ("+doubt", "doubt"), ("+doubt90", "doubt"), ("+doubt80", "doubt")):
        if spec.endswith(tail): p = Lib(spec.removesuffix(tail), dev); p.mode = mode; p.sure = {"+doubt90": .9, "+doubt80": .8}.get(tail, .98); return p
    return Plain(spec, dev)

def ask(nets, who, e, on):
    """one look for every active row by the network that owns the seat to move"""
    n = np.diff(e.legal[1]); wide = int(n[on].max()); N = len(e.first); pad = np.full((N, wide), -1, np.int64); pr = np.zeros((N, wide)); raw = np.zeros((N, 3), np.float32); own = who[on, e.seat[on]]
    for k, p in enumerate(nets):
        r = on[own == k]
        for lo in range(0, len(r), 1024): q = r[lo:lo + 1024]; d, lg, v = p.look(e, q); w = d.shape[1]; pad[q, :w] = d; pr[q, :w] = soft(lg, d); raw[q] = v
    return pad, pr, raw
