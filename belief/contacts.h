#pragma once
#include "evidence.h"
#include <array>
#include <stdexcept>
#include <vector>

namespace jq {
struct OpeningContacts {
  bool marked = false;
  bool bomb_changes_outcome = false;
};
inline OpeningContacts opening_contacts(const Observation& before, const OpeningMarks& marks,
                                         const Rules& rules) {
  OpeningContacts result;
  std::vector<Move> legal;
  gen_moves(before, before.viewer, legal);
  for (const auto move : legal) {
    const unsigned ranks = marks.ranks[move.to];
    if (before.rank_at(move.to) != Unknown || !ranks || (ranks & (1u << Bomb))) continue;
    result.marked = true;
    const int attacker = before.rank_at(move.from);
    result.bomb_changes_outcome |= collision_outcome_mask(attacker,ranks,rules) !=
                                   collision_outcome_mask(attacker,ranks | (1u << Bomb),rules);
  }
  return result;
}
struct SurvivorEvidence {
  std::array<unsigned, kNodes> collision{};
  std::array<unsigned, kNodes> after_move{};

  int encounters = 0, first_moves = 0;
  void advance(const Observation& before, const Observation& after, Move move, Outcome outcome,
               const OpeningMarks& opening, unsigned route, const Rules& rules) {
    constexpr unsigned mine = 1u << Mine;
    if (outcome == Outcome::DefenderWins) {
      if (before.turn == before.viewer && before.rank_at(move.from) == Platoon &&
          before.rank_at(move.to) == Unknown && !opening.moved[move.to] && (opening.ranks[move.to] & mine)) {
        const auto candidates = public_defender_ranks(Platoon,outcome,rules) & opening.ranks[move.to];
        if ((candidates & mine) && !collision[move.to]) {
          collision[move.to] = candidates;
          ++encounters;
        }
      }
    } else {
      const bool attacker_lives = outcome == Outcome::Move || outcome == Outcome::AttackerWins;
      if (attacker_lives && collision[move.from] && !after_move[move.from]) ++first_moves;
      collision[move.to] = attacker_lives ? collision[move.from] : 0;
      after_move[move.to] = attacker_lives ? (after_move[move.from] ? after_move[move.from] :
                                             collision[move.from]) & route : 0;
      if (collision[move.to] && !after_move[move.to])
        throw std::runtime_error("survivor evidence contradicts observed route");
    }
    collision[move.from] = after_move[move.from] = 0;
    for (int node = 0; node < kNodes; ++node)
      if (after.seat_at(node) < 0) collision[node] = after_move[node] = 0;
  }
};

inline bool survivor_changes_attack(const Observation& before, const SurvivorEvidence& evidence,
                                    const Rules& rules) {
  std::vector<Move> legal;
  gen_moves(before,before.viewer,legal);
  for (const auto move : legal) {
    const int target = move.to, owner = before.seat_at(target);
    if (!evidence.after_move[target] || before.rank_at(move.from) != Engineer ||
        before.rank_at(target) != Unknown || owner != Board::get().node(target).seat ||
        !deployment_rank_allowed(target,Mine)) continue;
    // Toggle only the mine possibility. Other observed route exclusions stay fixed.
    const unsigned narrowed = evidence.after_move[target];
    const unsigned counterfactual = narrowed | (evidence.collision[target] & (1u << Mine));
    if (collision_outcome_mask(Engineer,narrowed,rules) !=
        collision_outcome_mask(Engineer,counterfactual,rules)) return true;
  }
  return false;
}
}
