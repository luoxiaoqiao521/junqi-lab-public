#pragma once
#include "../../belief/collision.h"
#include "../../belief/seat_posterior.h"

// This translation boundary has no referee state, replay row, result or hindsight label.
namespace bd1 {
using namespace jq;
using Models=std::array<BehaviourLikelihood,4>;
struct Parameters {
  const OpeningPrior& human;
  const OpeningPrior& library;
  const Models& behaviour;
};

enum Arm { A, BH, CH, BL, CL, Arms };
enum Class { Won, Lost, Both, MineHit, BombHit, FlagHit, Classes };
inline int category(int attacker,int defender,Outcome result) {
  if (attacker==Bomb || defender==Bomb) return BombHit;
  if (defender==Mine) return MineHit;
  if (defender==Flag) return FlagHit;
  return result==Outcome::AttackerWins ? Won : result==Outcome::DefenderWins ? Lost : Both;
}

struct Forecast {
  RankProbabilities attacker{}, defender{};
  std::array<double,Classes> outcome{};
  std::array<double,kSeats> headquarters{-1,-1,-1,-1};
  double lose=0;

  void combine(const Rules& rules) {
    for (int a=Bomb;a<RankCount;++a) if (attacker[a])
      for (int d=Flag;d<RankCount;++d) if (defender[d]) {
        const auto result=resolve(a,d,rules);
        const auto mass=attacker[a]*defender[d];
        outcome[category(a,d,result)]+=mass;
        if (result==Outcome::DefenderWins) lose+=mass;
      }
  }
};
using Forecasts=std::array<Forecast,Arms>;

inline RankProbabilities stock(const Observation& view,const OpeningMarks& marks,int node) {
  RankProbabilities weights{};
  const auto mask=compatible_rank_mask(view,marks,node);
  const int seat=view.seat_at(node);
  for (int rank=Flag;rank<RankCount;++rank)
    if (mask&(1u<<rank)) weights[rank]=kRankCount[rank]-marks.removed[seat].confirmed[rank];
  for (int n=0;n<kNodes;++n)
    if (view.seat_at(n)==seat && view.rank_at(n)!=Unknown && weights[view.rank_at(n)]>0)
      --weights[view.rank_at(n)];
  double total=0;
  for (double p:weights) total+=p;
  expect_value(total>0,"no remaining stock");
  for (auto& p:weights) p/=total;
  return weights;
}

inline RankProbabilities distribution(const Observation& view,const OpeningMarks& marks,
                                      const SeatPosterior* joint,int node) {
  const auto rank=view.rank_at(node);
  if (rank!=Unknown) {
    RankProbabilities certain{};
    certain[rank]=1;
    return certain;
  }
  if (!joint) return stock(view,marks,node);
  for (size_t i=0;i<joint->unknown;++i)
    if (joint->nodes[i]==node) return joint->posterior[i];
  throw std::runtime_error("missing posterior row");
}

inline int hq(int seat,int side) { return Board::get().seat_node(seat,5,side?3:1); }

inline void assign(Forecast& forecast,const Observation& view,const OpeningMarks& marks,int seat,
                   Move move,bool flag,const SeatPosterior* joint) {
  const auto prob=[&](int node) { return distribution(view,marks,joint,node); };
  if (view.seat_at(move.from)==seat) forecast.attacker=prob(move.from);
  if (view.seat_at(move.to)==seat) forecast.defender=prob(move.to);
  if (flag) {
    const auto mass=[&](int node) { return view.seat_at(node)==seat ? prob(node)[Flag] : 0.; };
    const double left=mass(hq(seat,0)),right=mass(hq(seat,1));
    expect_value(left+right>0,"unrevealed live flag missing");
    forecast.headquarters[seat]=left/(left+right);
  }
}

inline Forecasts predict(const Observation& view,OpeningMarks marks,const BehaviourHistory& history,
                         Move move,const Rules& rules,const Parameters& parameters) {
  Forecasts forecasts{};
  const int actor=view.seat_at(move.from), target=view.seat_at(move.to);
  expect_value(actor==view.turn && target>=0 && view.team(actor)!=view.team(target),"contact required");
  marks.ranks[move.from]&=public_route_ranks(view,move);
  const BehaviourEvidence evidence{history,parameters.behaviour[std::clamp(view.ply/40-1,0,3)]};
  for (int seat=0;seat<kSeats;++seat) {
    const bool visible=seat==view.viewer || (view.team(seat)==view.team(view.viewer) &&
      ((actor==seat && view.rank_at(move.from)!=Unknown) || (target==seat && view.rank_at(move.to)!=Unknown)));
    const bool flag=!(view.revealed_flags&(1u<<seat)) && seat!=view.viewer &&
      ((view.seat_at(hq(seat,0))==seat && view.rank_at(hq(seat,0))==Unknown) ||
       (view.seat_at(hq(seat,1))==seat && view.rank_at(hq(seat,1))==Unknown));
    if (actor!=seat && target!=seat && !flag) continue;
    if (!visible) constrain_rank_inventory(view,marks,seat);
    assign(forecasts[A],view,marks,seat,move,flag,nullptr);
    for (int arm=BH;arm<Arms;++arm) {
      if (visible) { assign(forecasts[arm],view,marks,seat,move,flag,nullptr); continue; }
      const auto& prior=arm==BH || arm==CH ? parameters.human : parameters.library;
      const auto joint=seat_posterior(view,marks,seat,prior,arm==CH || arm==CL ? &evidence : nullptr);
      assign(forecasts[arm],view,marks,seat,move,flag,&joint);
    }
  }
  for (auto& forecast:forecasts) forecast.combine(rules);
  return forecasts;
}
}
