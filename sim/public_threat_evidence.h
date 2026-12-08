#pragma once
#include "replay_deadline.h"
#include "../belief/collision.h"
#include "../core/state.h"
#include <optional>

namespace jq {
// A complete native step makes the flag-removal retirement reason public.
inline std::optional<bool> settled_flag_capture(const Observation& before,const StepInfo& event,
                                                 const Rules& rules) {
  if (!rules.flag_eliminates ||
      (event.outcome!=Outcome::AttackerWins && event.outcome!=Outcome::BothRemoved) ||
      Board::get().node(event.move.to).kind!=NodeKind::HQ) return std::nullopt;
  const int defender=before.seat_at(event.move.to);
  expect_value(defender>=0 && defender<kSeats,"flag settlement has no defending seat");
  return event.exit_reason[defender]==ExitReason::FlagRemoved;
}

inline std::optional<Move> visible_intercept(const SeatDecision& decision,const OpeningMarks& marks,
                                             const Rules& rules,Move fallback,const PublicThreat& threat) {
  if(threat.origins!=1 || !threat.forced || rules.draw_before_win || !rules.flag_eliminates)
    return std::nullopt;
  const auto& view=decision.observation;
  const auto removes=[&](Move move) {
    if(move.to!=threat.target) return false;
    const auto outcomes=collision_outcome_mask(view.rank_at(move.from),compatible_rank_mask(view,marks,move.to),rules);
    return outcomes!=0 && !(outcomes&(1u<<static_cast<unsigned>(Outcome::DefenderWins)));
  };
  if(removes(fallback) || public_flag_finish(decision,fallback,rules)) return std::nullopt;
  std::optional<Move> best;
  for(auto move:decision.actions)
    if(removes(move) && (!best || score_move(view,move).total()>score_move(view,*best).total())) best=move;
  return best;
}
}
