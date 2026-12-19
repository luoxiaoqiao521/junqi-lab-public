#pragma once
#include "selective.h"

namespace hv {
// B is refitted under the evidence support, never overwriting visible
// ranks. The live inventory bounds include uncertainty about casualties.
inline void refine(Position& pos,const History& h,const Activity& a,const Forest& model,
                   bool dark,double shrink) {
  if (shrink==0) return;
  expect_value(!model.roots.empty(),"missing posterior model");
  const auto& v=h.view;
  for (int s=0;s<kSeats;++s) {
    if (pos.board.out[s] || s==v.viewer || (!dark && team_of(s)==team_of(v.viewer))) continue;
    auto marks=h.personal;
    constrain_rank_inventory(v,marks,s);
    const SeatRankInventory inventory(v,marks,s);
    SeatPosterior tilted;
    int known[RankCount]{};
    for (size_t i=0;i<inventory.live;++i) {
      const int n=inventory.nodes[i];
      if (v.rank_at(n)!=Unknown) { ++known[v.rank_at(n)]; continue; }
      const auto& base=pos.at(n);
      const auto j=tilted.unknown++;
      tilted.nodes[j]=n;
      auto& p=tilted.independent[j];
      p=base;
      if (base[Flag]>0 || *std::max_element(base.begin(),base.end())>=1.-1e-9) continue;
      for (int r=Flag;r<RankCount;++r) if (base[r]>0)
        p[r]*=std::exp(shrink*model.score(features(v,marks,a,n,base,r,dark)));
      do1::normalize(p,"posterior mass");
    }
    if (tilted.unknown==0) continue;
    seat_posterior_detail::Ranges limits{};
    for (int r=Flag;r<RankCount;++r) {
      const auto bounds=category_rank_count(inventory,r,0,inventory.live);
      limits[r]={bounds.minimum-known[r],bounds.maximum-known[r]};
    }
    // If the bounded projection fails to converge, keep the original
    // feasible posterior for that entire seat.
    if (!seat_posterior_detail::project_intervals(tilted,limits)) continue;
    for (size_t i=0;i<tilted.unknown;++i) {
      const int n=tilted.nodes[i];
      auto& p=pos.p[pos.board.id_at[n]];
      const auto bits=do1::mask(p);
      for (int r=Flag;r<RankCount;++r) p[r]=.04*p[r]+.96*tilted.posterior[i][r];
      expect_value(bits==do1::mask(p),"posterior changed support");
    }
  }
}

inline do1::Choice original_tree(const Position& root,int viewer,const Config& cfg,bool dark) {
  do2::Tree tree{cfg,viewer,false,false,!dark};
  do1::Choice x{};
  for (int d=1;d<=cfg.depth;++d) {
    Move m;
    try {
      const double score=tree.value(root,d,kNone,&m);
      expect_value(std::isfinite(score),"nonfinite value");
      x.move=m; x.value=score; x.depth=d;
    } catch (const v5::detail::OutOfNodes&) { break; }
  }
  expect_value(x.depth>0,"incomplete result");
  x.nodes=tree.nodes; x.extensions=tree.extensions; x.hits=tree.hits;
  return x;
}

struct Policy {
  const Config& cfg;
  const BeliefPackage& prior;
  const Forest& weights;
  bool dark;
  std::string variant;
  double shrink;
  Options options{variant};
  bool learning() const { return shrink>0; }
  do1::Choice choose(const History& h,const Activity& trace) const {
    expect_value(h.view.viewer==h.view.turn,"personal decision required");
    if (variant=="champ") {
      expect_value(!learning(),"reference drift");
      if (dark) return do2::select(h,prior,cfg,false);
      return do1::choose(h,prior,cfg);
    }
    auto p=dark ? do2::predict(h,prior) : prior.predict(h);
    refine(p,h,trace,weights,dark,shrink);
    if (variant=="belief") return original_tree(p,h.view.viewer,cfg,dark);
    Search search{cfg,options,h.view.viewer,team_of(h.view.viewer),dark};
    return search.choose(p);
  }
};

inline const Observation& checked_view(const Observation& v,bool dark) {
  expect_value(v.match==MatchKind::FourSeats && v.viewer>=0 && v.viewer<kSeats,"viewer outside match");
  bool live[kSeats]{};
  int flags[kSeats]{};
  for (int n=0;n<kNodes;++n) {
    const int s=v.seat_at(n),r=v.rank_at(n);
    expect_value(s>=kNone && s<kSeats,"invalid owner");
    const bool known=s>=0 && (s==v.viewer || (!dark && team_of(s)==team_of(v.viewer)));
    const bool public_flag=s>=0 && r==Flag && (v.revealed_flags&(1u<<s));
    expect_value(known ? r>=Flag && r<RankCount : r==Unknown || public_flag,"unfiltered observation");
    if (s>=0) {
      live[s]=true;
      if (public_flag) {
        expect_value(n==bd1::hq(s,0) || n==bd1::hq(s,1),"inconsistent flag observation");
        ++flags[s];
      }
    }
  }
  for (int s=0;s<kSeats;++s) if (live[s] && (v.revealed_flags&(1u<<s)))
    expect_value(flags[s]==1,"inconsistent flag observation");
  return v;
}

// An independent instance per seat. Public endpoints and settlement are
// observed events. The referee alone supplies a filtered next Observation.
struct Seat {
  bool dark;
  History history;
  Activity trace;
  Seat(const Observation& o,bool own_only) : dark(own_only),history(checked_view(o,dark)) {
    expect_value(o.ply==0,"initial observation required");
  }
  void advance(const Observation& v,Move m,Outcome y,const Policy& p) {
    checked_view(v,dark);
    expect_value(history.view.viewer==v.viewer && history.view.ply+1==v.ply && dark==p.dark,
                 "viewer, observation mode or prefix drift");
    if (p.learning()) trace.advance(history,m,y,p.prior,p.cfg,p.weights.enhanced());
    history.advance(v,m,y,p.cfg.rules);
  }
  do1::Choice choose(const Policy& p) const {
    expect_value(dark==p.dark,"observation mode drift");
    return p.choose(history,trace);
  }
};
} // namespace hv
