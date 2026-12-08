#pragma once
#include "../belief/behaviour.h"
#include "../core/state.h"
#include <iostream>

namespace bb_replay {
using namespace jq;
using Model=std::array<BehaviourLikelihood,4>;

inline Model read_model() {
  Model model{};
  for (auto& ply:model) for (auto& rank:ply) for (auto& probability:rank)
    expect_value(bool(std::cin>>probability) && probability>0 && probability<=1,
                 "invalid BB model");
  return model;
}

struct FitCounts {
  std::array<std::array<std::array<int,kBehaviourCells>,RankCount>,4> counts{};

  void evaluate(const State& truth,const Observation& view,const BehaviourHistory& behaviour,int index) {
    for (int node=0;node<kNodes;++node) {
      const int seat=view.seat_at(node);
      if (seat==kNone || view.team(seat)==view.team(view.viewer) || view.rank_at(node)!=Unknown) continue;
      for (int cell:behaviour.cells(node)) ++counts[index][truth.rank_at[node]][cell];
    }
  }

  void print(int id,int result,int length) const {
    std::cout<<id<<' '<<result<<' '<<length;
    for (const auto& ply:counts) for (const auto& rank:ply) for (int count:rank) std::cout<<' '<<count;
    std::cout<<'\n';
  }
};
}
