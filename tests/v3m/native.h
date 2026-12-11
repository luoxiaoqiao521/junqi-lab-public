#pragma once
#include "../../core/state.h"
#include "../../sim/private_session.h"
#include <memory>
#include <stdexcept>

#ifdef JQ_V3M_NATIVE
#include "../../private/v3_native/player.h"
#endif

namespace jq::v3m {

#ifdef JQ_V3M_NATIVE
// Match VF's test-only read of the frozen port's latched synchronization flag.
struct SyncProbe { friend bool v3::Player::* sync_flag(SyncProbe); };
template<bool v3::Player::*Flag> struct ReadSyncFlag {
  friend bool v3::Player::* sync_flag(SyncProbe) { return Flag; }
};
template struct ReadSyncFlag<&v3::Player::sync_broken>;
#endif

class NativeLineup {
 public:
  NativeLineup() = default;
  NativeLineup(bool enabled, const Rules& rules) {
    if (!enabled) return;
#ifdef JQ_V3M_NATIVE
    const std::array<int,kSeats> order{0,next_seat(0,rules),2,next_seat(2,rules)};
    for (int seat=0;seat<kSeats;++seat)
      players[seat]=std::make_unique<v3::Player>(PrivateSessionInit{seat,rules,order,1000});
#else
    (void)rules;
    throw std::invalid_argument("measurement executable lacks v3-native");
#endif
  }

  // A counterfactual starts with exactly the source's observation history.
  NativeLineup(const NativeLineup& other) : pending(other.pending) {
#ifdef JQ_V3M_NATIVE
    for (int seat=0;seat<kSeats;++seat)
      if (other.players[seat]) players[seat]=std::make_unique<v3::Player>(*other.players[seat]);
#endif
  }

  explicit operator bool() const {
#ifdef JQ_V3M_NATIVE
    return bool(players[0]);
#else
    return false;
#endif
  }

  Move choose(const Observation& view) {
#ifdef JQ_V3M_NATIVE
    auto& events=pending[view.viewer];
    auto& player=*players[view.viewer];
    const auto move=player.choose(view,events);
    if (player.*sync_flag(SyncProbe{})) throw std::runtime_error("v3-native synchronization fallback");
    events.clear();
    return move;
#else
    (void)view;
    throw std::logic_error("no v3-native session");
#endif
  }

  void observe(int ply, const StepInfo& event) {
    if (!*this) return;
    for (auto& events : pending)
      events.push_back({ply,event.seat,event.move,event.outcome,event.revealed_mask,
                        event.eliminated_mask,event.skipped_mask});
  }

 private:
  std::array<std::vector<PrivatePublicEvent>,kSeats> pending;
#ifdef JQ_V3M_NATIVE
  std::array<std::unique_ptr<v3::Player>,kSeats> players;
#endif
};

}  // namespace jq::v3m
