#pragma once
#include "score.h"
#include "../../sim/archive_review.h"

namespace bd1 {
struct Prefix {
  Observation view;
  OpeningMarks marks;
  BehaviourHistory history{};
  explicit Prefix(const Observation& initial) : view(initial),marks(view,true) {}

  void advance(const Observation& after,const StepInfo& event,const Rules& profile) {
    advance_contact_ranks(marks,view,after,event.move,event.outcome,profile);
    history.advance(event.move,event.outcome,after);
    view=after;
  }
};

inline void measure(const ArchiveRows& raw,const Parameters& parameters,IdentityVisibility mode,
                    const Rules& profile,Scores& scores,int plies,int contacts) {
  ArchiveReview review;
  review.render_frames=false;
  init_state(review.state,raw.layouts,archive_first_seat(raw),profile);
  std::vector<Prefix> streams;
  for (int viewer=0;viewer<kSeats;++viewer) streams.emplace_back(observe(review.state,viewer,mode));
  for (int i=0;i<raw.entries;++i) {
    const auto row=raw.row(i);
    if (raw.byte(row)==245) {
      review.control(raw,row,i+1,profile);
      for (auto& stream:streams) {
        stream.view=observe(review.state,stream.view.viewer,mode);
        stream.history.retain(stream.view);
      }
      continue;
    }
    const State before=review.state;
    const int from=raw.point(row+2),to=raw.point(row+4);
    expect_value(raw.byte(row)==95 && from>=0 && to>=0,"bad move");
    const Move move{static_cast<uint8_t>(from),static_cast<uint8_t>(to)};
    const bool contact=streams.front().view.seat_at(to)!=kNone;
    std::array<Forecasts,kSeats> pending;
    if (contact) {
      --contacts;
      for (const auto& stream:streams)
        pending[stream.view.viewer]=predict(stream.view,stream.marks,stream.history,move,profile,parameters);
    }
    // Only now may the archive adapter consume the result and reveal fields.
    review.play(raw,row,i+1,profile);
    const auto& event=review.last;
    expect_value(contact==(event.outcome!=Outcome::Move) && move==event.move,"event alignment");
    const int phase=before.ply<=30 ? 0 : before.ply<=80 ? 1 : 2;
    for (auto& stream:streams) {
      const int viewer=stream.view.viewer;
      if (contact) for (int arm=0;arm<Arms;++arm)
        score(scores[phase][arm],pending[viewer][arm],before,event,viewer,mode==IdentityVisibility::OwnAndPublic);
      stream.advance(observe(review.state,viewer,mode),event,profile);
    }
  }
  expect_value(review.ended && review.captured_flag==kNone && review.state.ply==plies && contacts==0,
               "incomplete scoring pass");
}

inline OpeningPrior read_prior(const int* values) {
  OpeningPrior::Counts counts{};
  for (auto& row:counts) for (auto& weight:row) weight=*values++;
  return OpeningPrior(counts,*values);
}

inline Models read_models(const double* values) {
  Models models{};
  for (auto& checkpoint:models) for (auto& row:checkpoint) for (double& weight:row) {
    weight=*values++;
    expect_value(weight>0 && weight<=1,"invalid behaviour model");
  }
  return models;
}
}
