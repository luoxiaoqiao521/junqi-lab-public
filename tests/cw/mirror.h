#pragma once
#include "../../core/layout.h"
#include "../../core/state.h"
#include <array>

namespace cw_test {
using namespace jq;

inline int mirror_seat(int seat) { return seat==kNone ? kNone : (kSeats-seat)%kSeats; }

class Mirror {
  std::array<uint8_t,kNodes> nodes_{};
  std::array<int8_t,kPieces> pieces_{};
 public:
  Mirror() {
    const auto& board=Board::get();
    for (int n=0;n<kNodes;++n)
      nodes_[n]=static_cast<uint8_t>(board.at_grid(board.node(n).gr,16-board.node(n).gc));
    for (int seat=0;seat<kSeats;++seat)
      for (int i=0;i<kPiecesPerSeat;++i)
        for (int j=0;j<kPiecesPerSeat;++j)
          if (node(layout_slot_node(seat,i))==layout_slot_node(mirror_seat(seat),j))
            pieces_[seat*kPiecesPerSeat+i]=static_cast<int8_t>(mirror_seat(seat)*kPiecesPerSeat+j);
  }

  uint8_t node(int n) const { return nodes_.at(n); }
  int piece(int id) const { return id==kNone ? kNone : pieces_.at(id); }
  Move move(Move action) const { return {node(action.from),node(action.to)}; }
  unsigned mask(unsigned bits) const {
    unsigned mapped=0;
    for (int seat=0;seat<kSeats;++seat)
      if (bits&(1u<<seat)) mapped|=1u<<mirror_seat(seat);
    return mapped;
  }

  State state(const State& source) const {
    auto mapped=source;
    for (int n=0;n<kNodes;++n) {
      mapped.seat_at[node(n)]=static_cast<int8_t>(mirror_seat(source.seat_at[n]));
      mapped.rank_at[node(n)]=source.rank_at[n];
      mapped.id_at[node(n)]=static_cast<int8_t>(piece(source.id_at[n]));
    }
    for (int id=0;id<kPieces;++id) {
      mapped.alive[piece(id)]=source.alive[id];
      mapped.rank_of[piece(id)]=source.rank_of[id];
      mapped.node_of[piece(id)]=node(source.node_of[id]);
    }
    for (int seat=0;seat<kSeats;++seat) {
      mapped.out[mirror_seat(seat)]=source.out[seat];
      mapped.flag_revealed[mirror_seat(seat)]=source.flag_revealed[seat];
    }
    mapped.to_move=static_cast<int8_t>(mirror_seat(source.to_move));
    return mapped;
  }
};
}
