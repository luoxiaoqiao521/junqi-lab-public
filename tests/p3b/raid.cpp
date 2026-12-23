// Forced flag captures by ONE attacker against the best replies of both enemies, on the real board (diagnostic, reads the truth).
// usage: raid legal IN | raid solve IN K CAP | raid brute IN K        IN: records of 129 owner(int8) 129 kind(int8) turn(int8) alive(int8 bits)
// Partner and the attacker's other pieces stand still. Kinds: 0 engineer, 1..8 ranks, 9 mine, 10 bomb, 11 flag. Attackers: kinds 0..8.
// IN may be - (standard input). Built and called by attack_player.py. all: every winning first move as from:to:moves.
// Prints one line per record: solve -> least number of own moves to a forced capture (0 = none up to K, -1 = node limit), from, to, kind, victim.
#include "board.hpp"
#include <cstdio>
#include <fcntl.h>
#include <io.h>
#include <cstdlib>
#include <cstring>
#include <algorithm>
#include <bitset>
#include <vector>
using namespace junqi;
using Bits = std::bitset<kCells>;
struct Pos { signed char own[kCells], kind[kCells]; int alive; };
static const Board &B = Board::get();
static long long nodes, cap;
static bool brute = false; static int top = -1;                       // brute: every legal enemy move is a reply
static bool hits(int a, int d) { return a == 10 || d == 10 || d == 11 || (d == 9 ? true : true); }
static int survive(int a, int d) {              // attacker survives?
  if (a == 10 || d == 10) return 0;
  if (d == 11) return 1;
  if (d == 9) return a == 0;
  return a > d;
}
static int dies(int a, int d) {                 // defender removed?
  if (a == 10 || d == 10 || d == 11) return 1;
  if (d == 9) return a == 0;
  return a >= d;
}
template <class F> static void moves(const Pos &p, int s, F f) {   // f(target); a target may repeat
  int k = p.kind[s], o = p.own[s];
  if (o < 0 || k == 9 || k == 11 || B.terrain[s] == Terrain::Headquarters) return;
  auto can = [&](int d) { return p.own[d] < 0 || ((p.own[d] ^ o) & 1 && B.terrain[d] != Terrain::Camp); };
  for (int d : B.road[s]) if (can(d)) f(d);
  if (k == 0) {
    Bits seen; seen[s] = 1; int q[kCells], n = 0; q[n++] = s;
    for (int i = 0; i < n; ++i) for (int d : B.rail[q[i]]) if (!seen[d]) { seen[d] = 1; if (can(d)) f(d); if (p.own[d] < 0) q[n++] = d; }
  } else for (auto &r : B.rays[s]) for (int d : r) { if (can(d)) f(d); if (p.own[d] >= 0) break; }
}
static void put(Pos &p, int s, int d) {
  int a = p.kind[s], o = p.own[s];
  if (p.own[d] < 0) { p.own[d] = o; p.kind[d] = a; }
  else {
    int v = p.own[d], k = p.kind[d], sv = survive(a, k), dd = dies(a, k);
    if (sv) { p.own[d] = o; p.kind[d] = a; } else if (dd) p.own[d] = -1;
    if (k == 11) { p.alive &= ~(1 << v); for (int c = 0; c < kCells; ++c) if (p.own[c] == v) p.own[c] = -1; }
  }
  p.own[s] = -1;
}
// cells A may stop on or pass on routes to a flag of at most k moves (enemies standing still); empty if there is none
static bool route(const Pos &p, int A, int k, Bits &stops) {
  int a = p.kind[A], o = p.own[A]; signed char dist[kCells]; std::memset(dist, -1, sizeof dist);
  std::vector<std::vector<int>> pre(kCells); int q[kCells], n = 0, goal = -1, lim = k; dist[A] = 0; q[n++] = A; Pos t = p; t.own[A] = -1;
  std::vector<int> goals;
  for (int i = 0; i < n; ++i) {
    int c = q[i]; if (dist[c] >= lim) continue;
    auto so = t.own[c], sk = t.kind[c]; t.own[c] = o; t.kind[c] = a;
    moves(t, c, [&](int d) {
      if (p.own[d] >= 0 && d != A && !survive(a, p.kind[d])) return;
      if (dist[d] < 0) { dist[d] = dist[c] + 1; if (p.own[d] >= 0 && p.kind[d] == 11 && d != A) goals.push_back(d); else q[n++] = d; }
      if (dist[d] >= dist[c] + 1 || dist[c] + 1 <= lim) pre[d].push_back(c);
    });
    t.own[c] = so; t.kind[c] = sk;
  }
  (void)goal; if (goals.empty()) return false;
  // walk back: a cell is on a route if dist(cell) + remaining <= k
  signed char rem[kCells]; std::memset(rem, 100, sizeof rem); std::vector<int> w; for (int g : goals) { rem[g] = 0; w.push_back(g); }
  for (size_t i = 0; i < w.size(); ++i) for (int c : pre[w[i]]) if (rem[c] > rem[w[i]] + 1) { rem[c] = rem[w[i]] + 1; w.push_back(c); }
  for (int c = 0; c < kCells; ++c) if (dist[c] >= 0 && rem[c] < 100 && dist[c] + rem[c] <= k) {
    stops[c] = 1;
    if (a) { for (auto &r : B.rays[c]) for (size_t i = 0; i < r.size(); ++i) if (dist[r[i]] >= 0 && rem[r[i]] < 100 && dist[c] + 1 + rem[r[i]] <= k) for (size_t j = 0; j < i; ++j) stops[r[j]] = 1; }
    else if (dist[c] < k) for (int d = 0; d < 0; ++d) {}
  }
  if (!a) for (int c = 0; c < kCells; ++c) if (!B.rail[c].empty() && p.own[c] < 0) stops[c] = 1;   // an engineer may pass any rail cell
  return true;
}
static bool win(const Pos &p, int A, int k, int *to);
static bool holds(const Pos &p, int A, int k) {   // A just moved, k own moves left: do all replies fail?
  if (++nodes > cap) return false;
  const bool full = brute || k == top;
  if (!win(p, A, k, nullptr)) return false;       // not even against no reply
  int o = p.own[A], a = p.kind[A]; Bits lane; route(p, A, k, lane);
  struct M { int s, d; }; std::vector<M> r[2], any;
  for (int e = 0; e < 2; ++e) {
    int v = (o + 1 + 2 * e) % 4; if (!(p.alive >> v & 1)) continue;
    for (int s = 0; s < kCells; ++s) if (p.own[s] == v) {
      int b = p.kind[s]; bool danger = b == 10 || (b <= 8 && b >= a); Bits done; bool lose = false;
      moves(p, s, [&](int d) {
        if (done[d]) return; done[d] = 1;
        if (d == A) { if (dies(b, a)) lose = true; else if (full) r[e].push_back({s, d}); return; }
        bool rel = full || lane[d] || lane[s] || (p.own[d] >= 0 && p.kind[d] == 11);
        if (e == 0) any.push_back({s, d});
        if (!rel && danger && (p.own[d] < 0 || survive(b, p.kind[d]))) {   // a guard: from d it reaches a square of the route
          Pos t = p; put(t, s, d); t.own[A] = -1; moves(t, d, [&](int y) { rel = rel || lane[y]; });
        }
        if (rel) r[e].push_back({s, d});
      });
      if (lose) return false;
    }
  }
  if (!full && (p.alive >> ((o + 3) % 4) & 1)) for (auto &m : any) {   // the first enemy clears a line and the second one takes A
    if (B.terrain[A] == Terrain::Camp) break;
    Pos t = p; put(t, m.s, m.d); int v = (o + 3) % 4;
    for (int s = 0; s < kCells; ++s) if (t.own[s] == v && dies(t.kind[s], a)) { bool hit = false; moves(t, s, [&](int d) { hit = hit || d == A; }); if (hit) return false; }
  }
  for (int e = 0; e < 2; ++e) for (auto &m : r[e]) { Pos t = p; put(t, m.s, m.d); if (!win(t, A, k, nullptr)) return false; }
  for (auto &m : r[0]) { Pos t = p; put(t, m.s, m.d);
    if (!full) for (auto &n : r[1]) { if (t.own[n.s] < 0 || (t.own[n.s] ^ o) % 2 == 0) continue; bool ok = false; moves(t, n.s, [&](int d) { ok = ok || d == n.d; }); if (!ok) continue;
      Pos u = t; put(u, n.s, n.d); if (!win(u, A, k, nullptr)) return false; }
    else { int v = (o + 3) % 4; if (p.alive >> v & 1) for (int s = 0; s < kCells; ++s) if (t.own[s] == v) { bool bad = false; Bits done;
      moves(t, s, [&](int d) { if (bad || done[d]) return; done[d] = 1; if (d == A && dies(t.kind[s], a)) { bad = true; return; } Pos u = t; put(u, s, d); if (!win(u, A, k, nullptr)) bad = true; });
      if (bad) return false; } }
  }
  return nodes <= cap;
}
static bool win(const Pos &p, int A, int k, int *to) {
  if (k < 1) return false;
  Bits lane; if (!route(p, A, k, lane)) return false;
  int a = p.kind[A]; std::vector<int> c; Bits done; bool now = false;
  moves(p, A, [&](int d) { if (done[d]) return; done[d] = 1; if (p.own[d] >= 0 && p.kind[d] == 11) { now = true; if (to) *to = d; } else if (p.own[d] < 0 || survive(a, p.kind[d])) c.push_back(d); });
  if (now) return true;
  if (k == 1) return false;
  for (int d : c) { if (!lane[d]) continue; Pos t = p; put(t, A, d); Bits x; if (!route(t, d, k - 1, x)) continue; if (holds(t, d, k - 1)) { if (to) *to = d; return true; } if (nodes > cap) return false; }
  return false;
}
int main(int n, char **v) {
  if (!std::strcmp(v[2], "-")) _setmode(_fileno(stdin), _O_BINARY);
  FILE *f = std::strcmp(v[2], "-") ? std::fopen(v[2], "rb") : stdin; signed char b[260]; bool legal = !std::strcmp(v[1], "legal"); brute = !std::strcmp(v[1], "brute"); bool mix = !std::strcmp(v[1], "mix"), all = !std::strcmp(v[1], "all");
  int K = n > 3 ? std::atoi(v[3]) : 0; long long limit = n > 4 ? std::atoll(v[4]) : 2000000;
  while (std::fread(b, 1, 260, f) == 260) {
    Pos p; std::memcpy(p.own, b, 129); std::memcpy(p.kind, b + 129, 129); p.alive = b[259]; int turn = b[258];
    if (legal) { for (int s = 0; s < kCells; ++s) if (p.own[s] == turn) { Bits d; moves(p, s, [&](int x) { d[x] = 1; }); for (int x = 0; x < kCells; ++x) if (d[x]) std::printf("%d ", s * kCells + x); } std::printf("\n"); continue; }
    if (all) {   // every winning first move with its least k
      for (int s = 0; s < kCells; ++s) if (p.own[s] == turn && p.kind[s] <= 8) { Bits done, x; if (!route(p, s, K, x)) continue;
        moves(p, s, [&](int d) { if (done[d]) return; done[d] = 1; int a = p.kind[s];
          if (p.own[d] >= 0 && p.kind[d] == 11) { std::printf("%d:%d:1 ", s, d); return; }
          if (!x[d] || (p.own[d] >= 0 && !survive(a, p.kind[d]))) return; Pos t = p; put(t, s, d);
          for (int k = 2; k <= K; ++k) { nodes = 0; cap = limit; Bits y; if (route(t, d, k - 1, y) && holds(t, d, k - 1)) { std::printf("%d:%d:%d ", s, d, k); break; } } }); }
      std::printf("\n"); continue;
    }
    if (!std::strcmp(v[1], "one")) {   // raid one IN K CAP from to: does this first move win against EVERY first reply?
      int s = std::atoi(v[5]), d = std::atoi(v[6]); bool ok = p.own[d] >= 0 && p.kind[d] == 11;
      if (!ok && (p.own[d] < 0 || survive(p.kind[s], p.kind[d]))) { Pos t = p; put(t, s, d); for (int k = 2; k <= K && !ok; ++k) { nodes = 0; cap = limit; top = k - 1; ok = holds(t, d, k - 1); } }
      std::printf("%d\n", ok); continue;
    }
    if (mix) top = K - 1;
    int best = 0, bs = 0, bd = 0; bool over = false;
    for (int k = mix ? K : 1; k <= K && !best; ++k) for (int s = 0; s < kCells && !best; ++s) if (p.own[s] == turn && p.kind[s] <= 8) { nodes = 0; cap = limit; int d = -1; if (win(p, s, k, &d)) best = k, bs = s, bd = d; else if (nodes > cap) over = true; }
    std::printf("%d %d %d %d\n", best ? best : over ? -1 : 0, bs, bd, best ? p.kind[bs] : -1);
  }
}
