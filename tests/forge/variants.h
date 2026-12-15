#pragma once
#include "settings.h"
#include <bitset>

namespace forge {
enum Change { G1=1,G2=2,G3=4,G4=8,G5=16,G6=32,G7=64,G8=128,StepCache=256,TakeOnly=512,LeafTable=1024,G9=2048,
              D1=4096,D2=8192,GuardPly=16384,BombCheck=32768,RailCut=65536 };
inline const Json& fifth() {
  static const auto spec=parse_json(read_text("tests/forge/fifth.json"));
  return spec;
}
inline int changes(const std::string& name) {
  if (name=="v5rt") return 0;
  if (name=="G2" || name=="v51") return G2;
  if (name=="G3") return G3;
  if (name=="G4") return G4;
  if (name=="G8") return G8;
  if (name=="G1") return G2|G1;
  if (name=="G5") return G2|G5;
  if (name=="G6" || name=="v52") return G2|G6;
  if (name=="v51pack" || name=="v52pack") return G2|G1|TakeOnly|LeafTable|(name=="v52pack" ? G6 : 0);
  if (name=="G9") return G9;  // The frozen model specifies the champion it was trained against.
  if (name=="D1" || name=="D2" || name=="G7")
    return changes("v51pack")|(name=="D1" ? D1 : name=="D2" ? D2 : G7);
  if (name=="step") return G2|StepCache;
  if (name=="captures") return G2|TakeOnly;
  if (name=="leaf") return G2|LeafTable;
  if (name=="Guard" || name=="Bomb" || name=="Rail" || name=="Guard+Bomb" ||
      name=="Guard+Rail" || name=="Bomb+Rail" || name=="Guard+Bomb+Rail")
    return changes("v51pack") | (name.find("Guard")!=std::string::npos ? GuardPly : 0) |
      (name.find("Bomb")!=std::string::npos ? BombCheck : 0) |
      (name.find("Rail")!=std::string::npos ? RailCut : 0);
  throw std::invalid_argument("unknown candidate");
}
inline const Json& options() { return cfg.j.at("cycle"); }

using Flags=std::array<int,kSeats>;
inline Flags flags(const State& s) {
  Flags f{-1,-1,-1,-1};
  for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0 && s.rank_at[n]==Flag) f[s.seat_at[n]]=n;
  return f;
}

// Walk back from each flag to the first blockers. Core generation checks turns,
// camps and straight-line reachability for rail sources. HQ flags have road entrances only.
inline std::array<int,kSeats> reverse_hits(const State& s,const Flags& flag) {
  std::array<int,kSeats> hits{};
  const auto& b=Board::get();
  for (int target:flag) if (target>=0 && !s.out[s.seat_at[target]]) {
    std::bitset<kNodes> tried;
    auto inspect=[&](int from,bool road) {
      if (tried.test(from)) return;
      tried.set(from);
      const int e=s.seat_at[from];
      if (e<0 || s.out[e] || !can_leave_node(s.rank_at[from],from) || !can_enter(StateView{s},e,target)) return;
      if (road) { ++hits[e]; return; }
      std::vector<Move> legal;
      gen_piece_moves(StateView{s},e,from,legal);
      for (auto m:legal) if (m.to==target) ++hits[e];
    };
    for (int n:b.road(target)) inspect(n,true);
    if (!b.node(target).rail) continue;
    std::array<int,kNodes> queue{target};
    std::bitset<kNodes> seen; seen.set(target);
    int count=1;
    for (int i=0;i<count;++i) for (int n:b.rail_adj(queue[i])) if (!seen.test(n)) {
      seen.set(n);
      if (s.seat_at[n]<0) queue[count++]=n;
      else inspect(n,false);
    }
  }
  return hits;
}

inline int phase(int ply) {
  const auto& ends=options().at("phase_ends").array;
  return int(ply>=ends[0].integer())+int(ply>=ends[1].integer());
}
} // namespace forge
