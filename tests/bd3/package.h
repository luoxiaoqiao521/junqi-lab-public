#pragma once
#include "model.h"

// A single viewer's public prefix. No simulator state or label-bearing replay input.
namespace bd3 {
struct History {
  OpeningMarks marks;
  Trace trace;
  int viewer,ply;
  explicit History(const Observation& v) : marks(v,true),viewer(v.viewer),ply(v.ply) {
    expect_value(v.ply==0,"complete prefix required");
  }
  void advance(const Observation& before,const Observation& after,Move m,Outcome outcome,const Rules& rules) {
    expect_value(before.viewer==viewer && after.viewer==viewer && before.ply==ply && after.ply==ply+1,
                 "history discontinuity");
    trace.advance(before,marks,m,outcome);
    advance_contact_ranks(marks,before,after,m,outcome,rules);
    ply=after.ply;
  }
};

struct Prediction {
  std::array<RankProbabilities,kNodes> ranks{};
  std::array<double,Classes> outcome{};
  std::array<double,kSeats> left{-1,-1,-1,-1};
  bool operator==(const Prediction& other) const {
    return ranks==other.ranks && left==other.left && outcome==other.outcome;
  }
};

struct BeliefPackage {
  const OpeningPrior& prior;
  const Rules& rules;
  bool dark;
  const Model* learned;

  Prediction predict(const Observation& v,const History& history,Move announced) const {
    expect_value(v.viewer==history.viewer && v.ply==history.ply && v.match==MatchKind::FourSeats,
                 "wrong prefix");
    expect_value(announced.from<kNodes && announced.to<kNodes && v.turn==v.seat_at(announced.from) &&
                 v.seat_at(announced.to)>=0 && v.team(v.turn)!=v.team(v.seat_at(announced.to)),
                 "announced contact required");
    auto marks=history.marks;
    marks.ranks[announced.from]&=public_route_ranks(v,announced);
    Prediction out;
    Forecast base;
    std::array<bool,kSeats> hidden{};
    for (int n=0;n<kNodes;++n) {
      const int s=v.seat_at(n);
      if (s<0) continue;
      if (v.rank_at(n)==Unknown) {
        expect_value(s!=v.viewer && (dark || v.team(v.viewer)!=v.team(s)),"masked visible seat");
        hidden[s]=true;
      } else {
        out.ranks[n][v.rank_at(n)]=1;
        if (v.rank_at(n)==Flag) out.left[s]=double(n==hq(s,0));
      }
    }
    for (int s=0;s<kSeats;++s) if (hidden[s]) {
      constrain_rank_inventory(v,marks,s);
      const auto joint=seat_posterior(v,marks,s,prior);
      for (size_t i=0;i<joint.unknown;++i) out.ranks[joint.nodes[i]]=joint.posterior[i];
      if (out.left[s]>=0) continue;
      const auto mass=[&](int n){return v.seat_at(n)==s ? out.ranks[n][Flag] : 0.;};
      const double l=mass(hq(s,0)),r=mass(hq(s,1));
      expect_value(l+r>0,"missing flag");
      base.headquarters[s]=out.left[s]=l/(l+r);
    }
    base.attacker=out.ranks[announced.from];
    base.defender=out.ranks[announced.to];
    base.combine(rules);
    out.outcome=base.outcome;
    if (learned) {
      Inputs input;
      input.emit(v,history.marks,history.trace,announced,dark,prior,base);
      const auto result=learned->infer(input,dark);
      std::copy_n(result[Attack].begin(),Classes,out.outcome.begin());
      for (int i=0;i<input.heads[Piece].count();++i)
        std::copy_n(result[Piece].data()+i*RankCount,RankCount,out.ranks[int(input.heads[Piece].row(i)[4])].begin());
      for (int i=0;i<input.heads[Headquarters].count();++i)
        out.left[int(input.heads[Headquarters].row(i)[4])]=result[Headquarters][i*2+1];
    }
    return out;
  }
};
}
