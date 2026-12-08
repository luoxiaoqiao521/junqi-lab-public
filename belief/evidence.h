#pragma once
#include "../core/board.h"
#include "../core/expect.h"
#include "../core/layout.h"
#include "../core/moves.h"
#include "../core/rules.h"
#include "../observe/observation.h"
#include <algorithm>
#include <array>
#include <vector>

namespace jq {
constexpr unsigned all_evidence_ranks = (1u << RankCount) - 1;
inline unsigned public_route_ranks(const Observation& before, Move move) {
  if (move.from >= kNodes || move.to >= kNodes || before.seat_at(move.from) < 0)
    return all_evidence_ranks;
  Observation hypothesis = before;
  unsigned compatible = 0;
  std::vector<Move> moves;
  for (int rank = Flag; rank < RankCount; ++rank) {
    hypothesis.ranks[move.from] = static_cast<int8_t>(rank);
    moves.clear();
    gen_piece_moves(hypothesis, before.seat_at(move.from), move.from, moves);
    if (std::find(moves.begin(), moves.end(), move) != moves.end()) compatible |= 1u << rank;
  }
  return compatible;
}
inline unsigned public_defender_ranks(int known_attacker, Outcome outcome, const Rules& rules) {
  if (known_attacker < Bomb || known_attacker >= RankCount || outcome == Outcome::Move)
    return all_evidence_ranks;
  unsigned compatible = 0;
  for (int rank = Flag; rank < RankCount; ++rank)
    if (resolve(known_attacker, rank, rules) == outcome) compatible |= 1u << rank;
  return compatible;
}
struct RemovedRanks {
  std::array<uint16_t,kPiecesPerSeat> masks{};
  std::array<uint8_t,RankCount> confirmed{};
  unsigned exhausted=0;
  uint8_t size=0;

  void add(unsigned mask) {
    expect_value(mask && size<kPiecesPerSeat,"invalid collision loss evidence");
    masks[size++]=static_cast<uint16_t>(mask);
    if ((mask&(mask-1))!=0) return;
    for (int rank=Flag;rank<RankCount;++rank) if (mask==(1u<<rank)) {
      expect_value(++confirmed[rank]<=kRankCount[rank],"confirmed losses exceed rank inventory");
      if (confirmed[rank]==kRankCount[rank]) exhausted|=mask;
    }
  }
};

struct OpeningMarks {
  std::array<unsigned, kNodes> ranks{};
  std::array<bool, kNodes> moved{};
  std::array<int, kNodes> origin{};
  std::array<RemovedRanks,kSeats> removed{};
  OpeningMarks(const Observation& initial, bool complete_opening) {
    for (int node = 0; node < kNodes; ++node) {
      if (initial.seat_at(node) < 0) continue;
      origin[node] = complete_opening && initial.ply==0 ? node : kNone;
      ranks[node] = all_evidence_ranks;
      if (!complete_opening || initial.ply != 0 || initial.seat_at(node) != Board::get().node(node).seat)
        continue;
      ranks[node] = 0;
      for (int rank = Flag; rank < RankCount; ++rank)
        if (deployment_rank_allowed(node, rank)) ranks[node] |= 1u << rank;
    }
  }
  void advance(Move move, Outcome outcome, const Observation& after, unsigned route=all_evidence_ranks) {
    if (outcome == Outcome::Move || outcome == Outcome::AttackerWins) {
      constexpr unsigned immobile=(1u << Flag) | (1u << Mine);
      const unsigned possible=ranks[move.from] & route & ~immobile;
      expect_value(possible != 0, "inconsistent public route history");
      ranks[move.to]=possible;
      moved[move.to]=true;
      origin[move.to]=origin[move.from];
    }
    ranks[move.from] = 0;
    moved[move.from] = false;
    origin[move.from] = 0;
    for (int node = 0; node < kNodes; ++node)
      if (after.seat_at(node) < 0) { ranks[node] = 0; moved[node] = false; origin[node] = 0; }
  }
};
inline void advance_public_ranks(OpeningMarks& marks, const Observation& before,
                                 const Observation& after, Move move, Outcome outcome) {
  const bool surviving_dark_mover=before.rank_at(move.from) == Unknown &&
    (outcome == Outcome::Move || outcome == Outcome::AttackerWins);
  marks.advance(move,outcome,after,surviving_dark_mover ? public_route_ranks(before,move) : all_evidence_ranks);
}

inline unsigned collision_outcome_mask(int attacker, unsigned defenders, const Rules& rules) {
  unsigned outcomes = 0;
  for (int rank = Flag; rank < RankCount; ++rank)
    if (defenders & (1u << rank)) outcomes |= 1u << static_cast<unsigned>(resolve(attacker,rank,rules));
  return outcomes;
}
}
