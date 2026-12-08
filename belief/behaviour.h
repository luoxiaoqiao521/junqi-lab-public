#pragma once
#include "opening_prior.h"
#include "../observe/observation.h"

namespace jq {

constexpr int kBehaviourCells=13;

// Only survivors need a history. A move transfers it, and a public removal
// clears it before a different piece can occupy that node.
class BehaviourHistory {
  struct Activity { uint8_t moves=0, attacks=0, defences=0; bool long_rail=false; };
  std::array<Activity,kNodes> activity_{};

 public:
  void retain(const Observation& view) {
    for (int node=0;node<kNodes;++node)
      if (view.seat_at(node)==kNone) activity_[node]={};
  }

  void advance(Move move,Outcome outcome,const Observation& after) {
    if (outcome==Outcome::Move || outcome==Outcome::AttackerWins) {
      auto mover=activity_[move.from];
      if (mover.moves<4) ++mover.moves;
      if (outcome==Outcome::AttackerWins && mover.attacks<2) ++mover.attacks;
      const auto& adjacent=Board::get().road(move.from);
      mover.long_rail|=std::find(adjacent.begin(),adjacent.end(),move.to)==adjacent.end();
      activity_[move.to]=mover;
    } else if (outcome==Outcome::DefenderWins && activity_[move.to].defences<2) {
      ++activity_[move.to].defences;
    }
    activity_[move.from]={};
    retain(after);
  }

  std::array<int,3> cells(int node) const {
    const auto& a=activity_[node];
    const int moves=a.moves>=4 ? 3 : a.moves>=2 ? 2 : a.moves;
    const int mobility=moves ? 2*moves-1+a.long_rail : 0;
    return {mobility,7+a.attacks,10+a.defences};
  }
};

using BehaviourLikelihood=std::array<std::array<double,kBehaviourCells>,RankCount>;

struct BehaviourEvidence {
  const BehaviourHistory& history;
  const BehaviourLikelihood& likelihood;

  void condition(int node,RankProbabilities& row) const {
    const auto cells=history.cells(node);
    double mass=0;
    for (int rank=Flag;rank<RankCount;++rank) {
      for (int cell:cells) row[rank]*=likelihood[rank][cell];
      mass+=row[rank];
    }
    expect_value(mass>0 && std::isfinite(mass),"invalid behaviour likelihood");
    for (auto& p:row) p/=mass;
  }
};
}
