#pragma once
#include "../belief/inventory.h"
#include "../belief/opening_prior.h"
#include <array>
#include <cmath>

namespace jq {
inline bool unknown_enemy_contact(const Observation& view, Move move) {
  const int target=view.seat_at(move.to);
  return target>=0 && view.rank_at(move.to)==Unknown && view.team(target)!=view.team(view.viewer);
}

inline int flag_collision_value(Outcome outcome) {
  switch (outcome) {
    case Outcome::AttackerWins: return 24;
    case Outcome::BothRemoved: return 4;
    case Outcome::DefenderWins: return -80;
    case Outcome::Move: return 0;
  }
  return 0;
}

inline bool certain_contact_loss(const Observation& view, Move move, const Rules& rules,
                                 const OpeningMarks& evidence) {
  if (!unknown_enemy_contact(view,move)) return false;
  const auto mask=compatible_rank_mask(view,evidence,move.to);
  const auto outcomes=collision_outcome_mask(view.rank_at(move.from),mask,rules);
  return outcomes==(1u<<static_cast<unsigned>(Outcome::DefenderWins));
}

inline int expected_contact_value(const Observation& view, Move move, const Rules& rules,
                                  const OpeningMarks& evidence, const OpeningPrior* prior=nullptr) {
  const int defender=view.seat_at(move.to), attacker=view.rank_at(move.from);
  const auto mask=compatible_rank_mask(view,evidence,move.to);
  const int origin=evidence.origin[move.to];
  if (prior && prior->supports(origin) && Board::get().node(origin).seat==defender) {
    const auto probabilities=prior->conditioned(origin,mask);
    double weighted=0;
    for (int rank=Flag;rank<RankCount;++rank)
      if (mask&(1u<<rank)) weighted+=probabilities[rank]*flag_collision_value(resolve(attacker,rank,rules));
    return static_cast<int>(std::lround(weighted));
  }
  std::array<int,RankCount> known{};
  for (int node=0;node<kNodes;++node)
    if (view.seat_at(node)==defender && view.rank_at(node)!=Unknown)
      ++known[view.rank_at(node)];
  int weighted=0, stock=0;
  for (int rank=Flag;rank<RankCount;++rank) if (mask&(1u<<rank)) {
    const int copies=rank_stock(view,evidence,defender,rank).on_board.maximum-known[rank];
    stock+=copies;
    weighted+=copies*flag_collision_value(resolve(attacker,rank,rules));
  }
  expect_value(stock>0,"unknown contact has no compatible remaining rank stock");
  return static_cast<int>(std::lround(static_cast<double>(weighted)/stock));
}
}
