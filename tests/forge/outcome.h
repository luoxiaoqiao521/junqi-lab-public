#pragma once
#include "variants.h"

namespace forge {
inline const Json& round_four() { return cfg.j.at("round4"); }
constexpr int Terms=RankCount+5;
using TermsVector=std::array<double,Terms>;
using Blend=std::array<double,2*Terms>;
struct OutcomeFeatures {
  TermsVector x{};
  double mg=0;
  double value(const Blend& weights) const {
    double result=0;
    for (int i=0;i<Terms;++i) result+=x[i]*(mg*weights[i]+(1-mg)*weights[Terms+i]);
    return result;
  }
  Blend design(double scale) const {
    Blend v{};
    for (int j=0;j<Terms;++j) {
      v[j]=scale*mg*x[j];
      v[Terms+j]=scale*(1-mg)*x[j];
    }
    return v;
  }
};

// Express the champion's existing score as signed contributions. A multiplier of one
// on both endpoints is the current evaluation, including the same heavy-piece factor.
template<class Lookup>
OutcomeFeatures outcome_features(const State& s,int team,const Lookup& lookup) {
  OutcomeFeatures v;
  int alive=0;
  auto f=lookup.root;
  for (int e=0;e<kSeats;++e) if (s.out[e]) f[e]=-1;
  const uint8_t (*rays[2])[kNodes]={lookup.for_team(s,0),lookup.for_team(s,1)};
  for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0) {
    ++alive;
    const int rank=s.rank_at[n],side=team_of(s.seat_at[n]),sign=side==team ? 1 : -1;
    v.x[rank]+=sign*cfg.value[rank];
    if (rank<Bomb) continue;
    const int d=rays[side][rank==Engineer][n];
    v.x[RankCount]+=sign*cfg.advance*std::max(0,cfg.range-d);
    if (d<=3) v.x[RankCount+std::max(1,d)]+=sign*cfg.pressure[std::max(1,d)-1]*(rank>=Regiment ? cfg.heavy : 1.);
  }
  const auto hits=reverse_hits(s,f);
  for (int seat=0;seat<kSeats;++seat)
    v.x[RankCount+4]+=(team_of(seat)==team ? 1 : -1)*cfg.threat_w*hits[seat];
  static const int full=pos(round_four(),"phase_full");
  v.mg=std::min(1.,double(alive)/full);
  return v;
}
inline const Blend& fitted() {
  static const Blend weights=[](){
    std::istringstream data(read_text(round_four().at("model").str()));
    Blend w{};
    for (double& v:w) require(bool(data>>v) && std::isfinite(v),"bad G7 weights");
    std::string extra;
    require(!(data>>extra),"trailing G7 weights");
    return w;
  }();
  return weights;
}

struct RailShell {
  std::array<std::vector<int>,kNodes> entry;
  template<class Distances> explicit RailShell(const Distances& distances) {
    for (int f=0;f<kNodes;++f) for (int n=0;n<kNodes;++n)
      if (Board::get().node(n).rail && distances[f][n]<=2) entry[f].push_back(n);
  }
};
// D1 scores direct hits with the extra urgency of the attacker moving now.
// D2 scores live enemy footholds on the rail within two road steps of this flag.
template<class Distances>
inline double danger(const State& s,int owner,int target,int mask,const Distances& distances) {
  static const RailShell rail(distances);
  static const double direct=pos(round_four(),"direct_cp")/100.,now=pos(round_four(),"immediate_cp")/100.;
  static const double arrival=pos(round_four(),"rail_cp")/100.;
  double score=0;
  auto foe=[&](int n){
    return s.seat_at[n]>=0 && team_of(s.seat_at[n])!=team_of(owner) && can_leave_node(s.rank_at[n],n);
  };
  if (mask&D1) {
    for (int n:Board::get().road(target)) if (foe(n)) score+=s.seat_at[n]==s.to_move ? now : direct;
  } else {
    for (int n:rail.entry[target]) if (foe(n)) score+=arrival;
  }
  return score;
}
} // namespace forge
