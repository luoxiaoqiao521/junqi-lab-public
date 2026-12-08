#pragma once
#include "../belief/public_history.h"
#include "../core/state.h"
#include "../observe/filter.h"
#include <optional>

namespace jq {
// Project referee events into the public view consumed by the shared history.
struct PublicReplyHistory : PublicEvidenceHistory {
  explicit PublicReplyHistory(const State& start, bool complete_opening, bool track_captures=false)
      : PublicEvidenceHistory(observe(start,kNone),complete_opening,track_captures) {}
  explicit PublicReplyHistory(const Observation& shared, bool complete_opening, bool track_captures=false)
      : PublicEvidenceHistory(shared,complete_opening,track_captures) {}

  using PublicEvidenceHistory::advance;
  void advance(const State& before,const State& after,const StepInfo& event,const Rules& rules,
               std::optional<bool> flag_capture=std::nullopt) {
    expect_value(event.seat==before.to_move,"event actor differs from predecessor");
    advance(observe(before,kNone),observe(after,kNone),event.move,event.outcome,rules,flag_capture);
  }

  // This fact is recorded in the public settlement details of the completed move.
  void advance_settlement(const State& before,const State& after,const StepInfo& event,const Rules& rules) {
    const auto shared=observe(before,kNone);
    expect_value(event.seat==shared.turn,"event actor differs from predecessor");
    advance(shared,observe(after,kNone),event.move,event.outcome,rules,settled_flag(shared,event,rules));
  }

  void advance_live(const State& before,const State& after,const StepInfo& event,const Rules& rules) {
    const auto shared=observe(before,kNone);
    expect_value(event.seat==shared.turn,"event actor differs from predecessor");
    PublicDepartures facts{0,event.skipped_mask};
    for (int seat=0;seat<kSeats;++seat) {
      if (event.exit_reason[seat]==ExitReason::MovablePiecesExhausted) facts.exhausted|=1u<<seat;
      if (event.exit_reason[seat]==ExitReason::NoLegalMove) facts.blocked|=1u<<seat;
    }
    PublicEvidenceHistory::advance_live(shared,observe(after,kNone),event.move,event.outcome,rules,
                                       settled_flag(shared,event,rules),facts);
  }

  static std::optional<bool> settled_flag(const Observation& shared,const StepInfo& event,const Rules& rules) {
    const int defender=shared.seat_at(event.move.to);
    std::optional<bool> captured;
    if (rules.flag_eliminates && defender>=0 &&
        (event.outcome==Outcome::AttackerWins || event.outcome==Outcome::BothRemoved))
      captured=event.exit_reason[defender]==ExitReason::FlagRemoved;
    return captured;
  }

  OpeningMarks public_support(Observation view) const {
    for (int node=0;node<kNodes;++node) {
      const int seat=view.seat_at(node);
      if (seat<0 || view.rank_at(node)!=Flag || !(view.revealed_flags&(1u<<seat)))
        view.ranks[node]=Unknown;
    }
    view.viewer=view.turn;
    return for_actor(view,marks());
  }

  void after_control(const State& state) { PublicEvidenceHistory::after_control(observe(state,kNone)); }

  void record_flag_resolution(const StepInfo& event) {
    uint8_t flag_removed_seats=0;
    for (int seat=0;seat<kSeats;++seat)
      if (event.exit_reason[seat]==ExitReason::FlagRemoved)
        flag_removed_seats|=static_cast<uint8_t>(1u<<seat);
    PublicEvidenceHistory::record_flag_resolution(event.move,event.outcome,flag_removed_seats);
  }
};
}
