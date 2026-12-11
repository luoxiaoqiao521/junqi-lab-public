#pragma once
#include "private_session.h"
#include <memory>
#include <stdexcept>

namespace jq {

bool has_private_player();
std::unique_ptr<PrivateSession> make_private_session(const PrivateSessionInit& init);

class PrivatePlayers {
 public:
  PrivatePlayers(bool enabled, const Rules& rules, bool supported_visibility) {
    if (!enabled) return;
    if (!has_private_player() || !supported_visibility)
      throw std::invalid_argument("v3-native requires a private build and four-dark or four-full observations");
    const std::array<int,kSeats> order{0,next_seat(0,rules),2,next_seat(2,rules)};
    for (int seat=0; seat<kSeats; ++seat)
      players_[seat]=make_private_session({seat,rules,order,1000});
  }

  explicit operator bool() const { return bool(players_[0]); }

  bool choose(const Observation& view, Move& move) {
    auto& events=pending_[view.viewer];
    move=players_[view.viewer]->choose(view,events);
    events.clear();
    return true;
  }

  void observe(const PrivatePublicEvent& event) {
    for (auto& events : pending_) events.push_back(event);
  }

 private:
  std::array<std::unique_ptr<PrivateSession>,kSeats> players_;
  std::array<std::vector<PrivatePublicEvent>,kSeats> pending_;
};

}  // namespace jq
