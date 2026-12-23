"""The same network with a faster input layer and attention: mathematically equal, checked against the original. install(policy) changes one CheckpointPolicy in place."""
import types, torch, torch.nn.functional as Fn
def _board(self, observation):
    """cell tokens = cell_projection(features), but the 512 history columns are summed only where a move starts or ends"""
    cells, ev, sup = observation["cells"], observation["history"], observation["piece_support"]; W, bias = self.cell_projection.weight, self.cell_projection.bias; dt = W.dtype; B, C = cells.shape[:2]; kinds, seats, H = self.kind_bits.numel(), self.seats, self.history_length
    c = cells.long(); at = [0, 4, 4 + seats + 1, 4 + seats + 1 + kinds + 1, 4 + seats + 1 + 2 * (kinds + 1)]; T = W.t()
    out = Fn.embedding(c[..., 0], T[at[0]:at[1]]) + Fn.embedding(c[..., 1] + 1, T[at[1]:at[2]]) + Fn.embedding(c[..., 2] + 1, T[at[2]:at[3]]) + Fn.embedding(c[..., 3] + 1, T[at[3]:at[4]])
    n = at[4]; dense = torch.cat((cells[..., 4:6].to(dt), (cells[..., 6:8].to(dt) - 8) / 8, ((sup.long().unsqueeze(-1) & self.kind_bits) != 0).to(dt)), -1); out = out + Fn.linear(dense, W[:, n:n + 4 + kinds], bias); n += 4 + kinds
    move, hit = T[n:n + H], T[n + H:n + 2 * H]; a, d = ev[..., 1].long(), ev[..., 2].long(); oka, okd = ((a >= 0) & (a < C)).to(dt)[..., None], ((d >= 0) & (d < C)).to(dt)[..., None]; r = ev[..., 3:4].clamp_min(0).to(dt) / 3
    row = torch.arange(B, device=cells.device)[:, None] * C; flat = out.reshape(B * C, -1).to(torch.float32)
    flat = flat.index_add(0, (row + d.clamp(0, C - 1)).reshape(-1), ((move + r * hit) * okd).reshape(B * H, -1).to(torch.float32)); flat = flat.index_add(0, (row + a.clamp(0, C - 1)).reshape(-1), (-move * oka).reshape(B * H, -1).to(torch.float32))
    return flat.reshape(B, C, -1)
def _encode(self, observation):
    s = observation["global"]; dt = self.cell_projection.weight.dtype; g = torch.cat((s[:, 2:4].float() / self.phase_scale, s[:, 6:6 + self.seats], Fn.one_hot(s[:, 11].long(), self.seats)), -1); value = self.value_token_projection(g.to(dt))
    if self.pass_policy is not None and "pass_remaining" in observation: value = value + self.pass_policy(observation["pass_history"], observation["pass_remaining"], value.dtype)
    x = self._board(observation)
    if self.use_capture_counts: x = x + self.capture_count_projection(observation["capture_counts"].unsqueeze(-1).to(dt))
    return self._encode_tokens(x, value)
def _layers(self, x, value):
    x = torch.cat((value[:, None], x), 1) + self.position; B, N, W = x.shape
    for l in self.layers:
        a = l.self_attn; q, k, v = Fn.linear(l.norm1(x), a.in_proj_weight, a.in_proj_bias).view(B, N, 3, a.num_heads, W // a.num_heads).permute(2, 0, 3, 1, 4).unbind(0)
        x = x + a.out_proj(Fn.scaled_dot_product_attention(q, k, v).transpose(1, 2).reshape(B, N, W)); x = x + l.linear2(torch.relu(l.linear1(l.norm2(x))))
    return self.norm(x)
def install(p, layers=True):
    m = p.model; m._board = types.MethodType(_board, m); m._encode = types.MethodType(_encode, m)
    if layers: m._encode_tokens = types.MethodType(_layers, m)
    return p
