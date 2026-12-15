#pragma once
#include "variants.h"

namespace forge {
inline const Json& third() { return cfg.j.at("round3"); }
using Features=std::array<double,10+2*RankCount>;

// Both the replay trainer and the online ranker receive a full-observation reconstruction.
template<class Distances>
Features features(const State& s,Move m,const Flags& f,const Distances& distance) {
  const auto& b=Board::get();
  const auto& roads=b.road(m.from);
  const bool capture=s.seat_at[m.to]>=0;
  const int rank=s.rank_at[m.from];
  const auto& d=rank==Engineer ? distance.engineer : distance.piece;
  int before=cfg.range,after=cfg.range;
  for (int seat=0;seat<kSeats;++seat) if (f[seat]>=0 && team_of(seat)!=team_of(s.to_move)) {
    before=std::min(before,int(d[m.from][f[seat]]));
    after=std::min(after,int(d[m.to][f[seat]]));
  }
  Features x{};
  x[0]=1;
  x[1]=std::find(roads.begin(),roads.end(),m.to)==roads.end();
  x[2]=b.node(m.to).kind==NodeKind::Camp;
  x[3]=capture;
  x[4]=b.node(m.from).rail;
  x[5]=b.node(m.to).rail;
  x[6]=double(before)/cfg.range;
  x[7]=double(after)/cfg.range;
  x[8]=double(before-after)/cfg.range;
  x[9]=after<=1;
  x[10+rank]=1;
  if (capture) x[10+RankCount+s.rank_at[m.to]]=1;
  return x;
}
inline double logit(const Features& weights,const Features& x) {
  return std::inner_product(weights.begin(),weights.end(),x.begin(),0.);
}
inline double logistic(double v) { return 1./(1.+std::exp(-std::clamp(v,-40.,40.))); }

struct Policy {
  int base=0,top=pos(third(),"top_k"),minimum=pos(third(),"min_depth");
  Features w{};
  explicit Policy(const Features& weights) : w(weights) {}
  Policy() {
    std::istringstream input(read_text(third().at("model").str()));
    std::string name;
    input>>name;
    require(name=="v51" || name=="v52" || name=="v51pack" || name=="v52pack","bad policy champion");
    base=changes(name);
    for (auto& v:w) require(bool(input>>v) && std::isfinite(v),"bad policy weight");
    require(!(input>>name),"trailing policy data");
  }
  template<class Distances>
  std::vector<uint8_t> narrow(const State& s,const std::vector<Move>& legal,const Distances& d,int depth) const {
    if (depth<minimum || legal.size()<=size_t(top)) return {};
    auto f=flags(s);
    std::vector<std::pair<double,size_t>> sorted;
    sorted.reserve(legal.size());
    for (size_t i=0;i<legal.size();++i) sorted.emplace_back(-logit(w,features(s,legal[i],f,d)),i);
    std::nth_element(sorted.begin(),sorted.begin()+top,sorted.end());
    std::vector<uint8_t> reduce(legal.size());
    for (size_t i=top;i<sorted.size();++i) {
      const auto j=sorted[i].second;
      reduce[j]=uint8_t(s.seat_at[legal[j].to]<0);
    }
    return reduce;
  }
};
inline const Policy& policy() { static const Policy p; return p; }
} // namespace forge
