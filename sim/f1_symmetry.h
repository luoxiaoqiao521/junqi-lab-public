#pragma once
#include "../core/state.h"
#include <stdexcept>

namespace jq::f1 {
// One quarter turn takes south to east in physical seat order.
inline int rotated_node(int node,int turns) {
  const auto& board=Board::get();
  const auto point=board.node(node);
  int row=point.gr, col=point.gc;
  for (int i=0;i<turns;++i) {
    const int next_row=16-col;
    col=row;
    row=next_row;
  }
  return board.at_grid(row,col);
}

inline State rotated_state(const State& state,int turns) {
  if (state.match!=MatchKind::FourSeats || turns<0 || turns>=kSeats)
    throw std::invalid_argument("seat rotation requires a four-seat state and 0–3 turns");
  State rotated=state;
  const auto seat_for=[turns](int seat) { return seat==kNone ? kNone : (seat+turns)%kSeats; };
  const auto id_for=[&](int id) {
    return id==kNone ? kNone : seat_for(id/kPiecesPerSeat)*kPiecesPerSeat+id%kPiecesPerSeat;
  };
  rotated.to_move=static_cast<int8_t>(seat_for(state.to_move));
  if (turns%2 && state.result==Result::Team0Wins) rotated.result=Result::Team1Wins;
  if (turns%2 && state.result==Result::Team1Wins) rotated.result=Result::Team0Wins;
  for (int seat=0;seat<kSeats;++seat) {
    rotated.out[seat_for(seat)]=state.out[seat];
    rotated.flag_revealed[seat_for(seat)]=state.flag_revealed[seat];
  }
  for (int id=0;id<kPieces;++id) {
    rotated.alive[id_for(id)]=state.alive[id];
    rotated.rank_of[id_for(id)]=state.rank_of[id];
    rotated.node_of[id_for(id)]=static_cast<uint8_t>(rotated_node(state.node_of[id],turns));
  }
  for (int node=0;node<kNodes;++node) {
    const int to=rotated_node(node,turns);
    rotated.seat_at[to]=static_cast<int8_t>(seat_for(state.seat_at[node]));
    rotated.rank_at[to]=state.rank_at[node];
    rotated.id_at[to]=static_cast<int8_t>(id_for(state.id_at[node]));
  }
  return rotated;
}
}  // namespace jq::f1
