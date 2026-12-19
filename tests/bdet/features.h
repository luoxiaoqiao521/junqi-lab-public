#pragma once
// BD1 bomb detector: player-side features of one hidden enemy piece (observation only, no referee state).
// Tracker follows pieces by node through public moves and public collision outcomes; it is advanced with the same
// (move, outcome) the View receives. features() reads the viewer's Observation, three belief layers and the tracker.
// Column layout = tests/bdet/fit.py NAMES (59 features):
//   0-11 L3 (B7, a.root) rank row, 12-23 L2 (HV3 joint_root), 24-35 L0 (do2::predict prior); Bomb = index 2
//   36 node zone relative to owner (0 owner, 1 owner+1, 2 owner+2, 3 owner+3, 4 centre), 37 r, 38 c (-1 centre),
//   39 node kind (0 post 1 camp 2 HQ 3 centre), 40 rail, 41 origin r, 42 origin c (owner frame), 43 moves made,
//   44 plies since last move (ply+1 if never moved), 45 moved flag, 46 attacks made, 47 collisions survived as
//   defender, 48 distance to the viewer's nearest own marshal/corps/division (99 none), 49 number of those within
//   2 moves, 50 distance to the owner's nearest HQ, 51 distance to the viewer's nearest HQ, 52 ply, 53 enemy side
//   (0 = viewer+1, 1 = viewer+3), 54 owner's flag public (marshal dead), 55 owner's hidden pieces, 56 owner's pieces
//   on board, 57 owner's pieces lost in mutual removals, 58 distance to the nearest viewer piece
#include <algorithm>
#include <array>
#include <vector>

namespace bdet {
using namespace jq;
constexpr int kFeat=59;

struct Tracker {
  std::array<int16_t,kNodes> origin,moves,last,attacks,held;
  std::array<int,kSeats> mutual{};
  explicit Tracker(const Observation& start) {
    for (int n=0;n<kNodes;++n) { origin[n]=start.seat_at(n)>=0 ? int16_t(n) : int16_t(-1); moves[n]=attacks[n]=held[n]=0; last[n]=-1; }
  }
  // `before` = the observation before the move (occupancy is public); outcome = public collision result.
  void advance(const Observation& before,Move m,Outcome y,int ply) {
    const int a=m.from,d=m.to,as=before.seat_at(a),ds=before.seat_at(d);
    auto take=[&](int to,int from){ origin[to]=origin[from]; moves[to]=moves[from]; last[to]=last[from];
                                    attacks[to]=attacks[from]; held[to]=held[from]; };
    auto clear=[&](int n){ origin[n]=-1; moves[n]=attacks[n]=held[n]=0; last[n]=-1; };
    const bool hit=ds>=0;
    ++moves[a]; last[a]=int16_t(ply); attacks[a]+=hit;
    if (!hit || y==Outcome::AttackerWins) take(d,a);
    else if (y==Outcome::DefenderWins) ++held[d];
    else if (y==Outcome::BothRemoved) { clear(d); ++mutual[as]; ++mutual[ds]; }
    clear(a);
  }
};

// Features of the hidden enemy piece at node n for viewer v (Observation o, ply t).
template<class Pos>
inline void features(const Observation& o,const Tracker& tr,const Pos& L3,const Pos& L2,const Pos& L0,int n,int t,float* f) {
  const int v=o.viewer,owner=o.seat_at(n);
  const auto& B=Board::get();
  const auto& dist=v5::detail::move_dist().piece;
  for (int k=0;k<RankCount;++k) { f[k]=float(L3.at(n)[k]); f[12+k]=float(L2.at(n)[k]); f[24+k]=float(L0.at(n)[k]); }
  const auto& nd=B.node(n);
  const auto& od=B.node(tr.origin[n]);
  f[36]=float(nd.seat<0 ? 4 : (nd.seat-owner+kSeats)%kSeats);
  f[37]=float(nd.r); f[38]=float(nd.c); f[39]=float(int(nd.kind)); f[40]=float(nd.rail);
  f[41]=float(od.r); f[42]=float(od.c);
  f[43]=float(tr.moves[n]); f[44]=float(tr.last[n]<0 ? t+1 : t-tr.last[n]); f[45]=float(tr.moves[n]>0);
  f[46]=float(tr.attacks[n]); f[47]=float(tr.held[n]);
  int dt=99,near=0,dm=99,dh=99,dv=99,hidden=0,on=0;
  for (int x=0;x<kNodes;++x) {
    const int s=o.seat_at(x);
    if (s==owner) { ++on; hidden+=o.rank_at(x)==Unknown; }
    if (s!=v) continue;
    dm=std::min(dm,int(dist[n][x]));
    const int k=o.rank_at(x);
    if (k==Marshal || k==Corps || k==Division) { dt=std::min(dt,int(dist[n][x])); near+=dist[n][x]<=2; }
  }
  for (int j=0;j<2;++j) { dh=std::min(dh,int(dist[n][bd1::hq(owner,j)])); dv=std::min(dv,int(dist[n][bd1::hq(v,j)])); }
  f[48]=float(dt); f[49]=float(near); f[50]=float(dh); f[51]=float(dv); f[52]=float(t);
  f[53]=float(owner==(v+1)%kSeats ? 0 : 1); f[54]=float((o.revealed_flags>>owner)&1);
  f[55]=float(hidden); f[56]=float(on); f[57]=float(tr.mutual[owner]); f[58]=float(dm);
}
} // namespace bdet
