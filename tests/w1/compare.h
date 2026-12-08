#pragma once
#include "../../sim/decision.h"

namespace w1 {
inline bool baseline_choose(const jq::DecisionScorer& scorer,jq::Rng& rng,jq::Move& selected) {
  const auto& view=scorer.view;
  if (scorer.kind==jq::DecisionKind::Random) return jq::random_move(view,rng,selected);
  if (view.viewer!=view.turn) return false;
  std::vector<jq::Move> moves;
  scorer.candidates(moves);
  const auto score=[&](jq::Move move){return scorer.score(move).total();};
  if (scorer.search.select(view,scorer.rules,scorer.prior,moves,rng,selected,score)) return true;
  return jq::preferred_move(moves,rng,selected,score);
}
}
