#pragma once
#include "../belief/inventory.h"
#include "visible_terminal.h"

namespace jq {
namespace immediate_win {
struct ProofBoard {
  State board;
  std::array<unsigned,kNodes> hidden{};
  int ambiguous=kNone;  // A move must target this piece for its rank to be enumerated.
  bool dark=false;

  bool proves(Move move,const Rules& rules) const {
    if (ambiguous!=kNone && move.to!=ambiguous) return false;
    const auto winner=team_of(board.to_move,board.match)==0 ? Result::Team0Wins : Result::Team1Wins;
    const auto wins=[&](State branch) {
      step(branch,move,rules);
      if (branch.result!=winner) return false;
      if (!dark) return true;
      for (int node=0;node<kNodes;++node)
        if (branch.seat_at[node]==board.to_move && can_leave_node(branch.rank_at[node],node)) return true;
      return false;
    };

    const unsigned ranks=hidden[move.to];
    if (!ranks) return wins(board);
    for (int rank=Flag;rank<RankCount;++rank) if (ranks&(1u<<rank)) {
      auto branch=board;
      branch.rank_at[move.to]=branch.rank_of[branch.id_at[move.to]]=static_cast<int8_t>(rank);
      if (!wins(branch)) return false;
    }
    return true;
  }
};

inline std::optional<ProofBoard> proof_board(const Observation& view,const OpeningMarks* marks) {
  if (view.viewer!=view.turn) return {};
  ProofBoard result{};
  auto representative=view;
  std::optional<OpeningMarks> unconstrained;
  for (int node=0;node<kNodes;++node) {
    const int owner=view.seat_at(node);
    if (owner==kNone || view.rank_at(node)!=Unknown) continue;
    if (owner==view.viewer) return {};
    if (!marks) {
      unconstrained.emplace(view,false);
      marks=&*unconstrained;
    }
    const unsigned ranks=compatible_rank_mask(view,*marks,node)&all_evidence_ranks;
    if (!ranks) return {};
    result.dark=true;
    result.hidden[node]=ranks;
    int first=Flag;
    while (!(ranks&(1u<<first))) ++first;
    representative.ranks[node]=static_cast<int8_t>(first);
    // Every first rail edge is also a road edge. Among ranks that can leave,
    // engineer routing changes the legal destinations, but not their existence.
    const bool movable=can_leave_node(first,node);
    for (int rank=first+1;rank<RankCount;++rank) {
      if (!(ranks&(1u<<rank)) || can_leave_node(rank,node)==movable) continue;
      if (result.ambiguous!=kNone) return {};
      result.ambiguous=node;
      break;
    }
  }
  const auto board=visible_terminal_board(representative);
  if (!board) return {};
  result.board=*board;
  return result;
}
}

inline std::optional<Move> provable_team_win(const Observation& view,const Rules& rules,const OpeningMarks* marks) {
  const auto proof=immediate_win::proof_board(view,marks);
  if (!proof) return {};
  std::vector<Move> moves;
  gen_moves(view,view.viewer,moves);
  for (const auto move:moves) if (proof->proves(move,rules)) return move;
  return {};
}

enum class LossRisk { Immediate, Reply, Safe };

inline LossRisk loss_risk(State board,Move move,const Rules& rules,std::vector<Move>& replies) {
  const int team=team_of(board.to_move,board.match);
  const auto loss=team==0 ? Result::Team1Wins : Result::Team0Wins;
  step(board,move,rules);
  if (board.result==loss) return LossRisk::Immediate;
  if (board.result!=Result::Ongoing || team_of(board.to_move,board.match)==team) return LossRisk::Safe;
  // This profile only retires the mover and defender. A reply cannot retire two defenders.
  if (rules.eliminate_exhausted_movers) {
    int defenders=0;
    for (int seat=0;seat<kSeats;++seat)
      defenders+=!board.out[seat] && team_of(seat,board.match)==team;
    if (defenders>1) return LossRisk::Safe;
  }
  legal_moves(board,replies);
  for (const auto reply:replies) {
    if (rules.eliminate_exhausted_movers && board.seat_at[reply.to]==kNone) continue;
    auto after=board;
    step(after,reply,rules);
    if (after.result==loss) return LossRisk::Reply;
  }
  return LossRisk::Safe;
}

// Returns the best available class, or nullopt when some identities are hidden.
inline std::optional<LossRisk> retain_best_risk(const Observation& view,const Rules& rules,std::vector<Move>& moves) {
  if (view.viewer!=view.turn || moves.empty()) return {};
  const auto board=visible_terminal_board(view);
  if (!board) return {};
  std::vector<Move> best, replies;
  auto safest=LossRisk::Immediate;
  for (const auto move:moves) {
    const auto risk=loss_risk(*board,move,rules,replies);
    if (risk<safest) continue;
    if (risk>safest) { safest=risk; best.clear(); }
    best.push_back(move);
  }
  moves.swap(best);
  return safest;
}
}
