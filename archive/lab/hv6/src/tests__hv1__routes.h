#pragma once
#include "../do2/search.h"

namespace hv {
using namespace jq;
using do1::Row;
using do1::Position;
using do1::History;
using do1::BeliefPackage;
using do2::Config;

// Only ranks with distinct legal destinations need separate calls to core.
// No proxy identity or hidden occupancy is used by this visitor.
template<class View,class Visit>
void routes(const View& v,int seat,int from,unsigned allowed,Visit visit) {
  struct Trial {
    const View& v;
    int rank;
    int seat_at(int n) const { return v.seat_at(n); }
    int team(int s) const { return v.team(s); }
    int rank_at(int) const { return rank; }
  };
  unsigned masks[kNodes]{};
  int dest[kNodes],count=0;
  constexpr unsigned e=1u<<Engineer;
  const auto collect=[&](int r,unsigned bits) {
    if (!bits) return;
    visit_piece_targets(Trial{v,r},seat,from,[&](int to) {
      if (!masks[to]) dest[count++]=to;
      masks[to]|=bits;
      return false;
    });
  };
  collect(Platoon,allowed&dark_proof::movable&~e);
  collect(Engineer,allowed&e);
  for (int i=0;i<count;++i) visit(dest[i],masks[dest[i]]);
}

inline double worth(const Row& p,const Config& cfg) {
  return std::inner_product(p.begin(),p.end(),cfg.value.values.begin(),0.);
}
inline double mass(const Row& p,unsigned domain) {
  double total=0;
  for (int r=Bomb;r<RankCount;++r) if (domain&(1u<<r)) total+=p[r];
  return total;
}
} // namespace hv
