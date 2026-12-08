#pragma once
#include "../observe/observation.h"
#include <array>
#include <cstddef>

namespace jq {
inline constexpr std::size_t repetition_window=24;

struct PublicPositionKey {
  std::array<int8_t,kNodes> seats, ranks;
  int turn;

  bool operator==(const PublicPositionKey& other) const {
    return turn==other.turn && seats==other.seats && ranks==other.ranks;
  }
};

inline PublicPositionKey public_position_key(const Observation& view) {
  PublicPositionKey key{};
  std::copy_n(view.seats,kNodes,key.seats.begin());
  std::copy_n(view.ranks,kNodes,key.ranks.begin());
  key.turn=view.turn;
  return key;
}

// One history per observer. Record the opening, then each settled move.
class PublicRepetition {
  std::array<PublicPositionKey,repetition_window> positions_{};
  std::size_t size_=0, next_=0;

public:
  bool record(const Observation& view) {
    const auto key=public_position_key(view);
    const bool repeated=std::find(positions_.begin(),positions_.begin()+size_,key)!=positions_.begin()+size_;
    positions_[next_]=key;
    size_=std::min(size_+1,repetition_window);
    next_=(next_+1)%repetition_window;
    return repeated;
  }
};
}
