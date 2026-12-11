#pragma once
#include "../../sim/decision.h"
#include "../../core/layout.h"
#include "../../sim/opening_prior_file.h"
#include <iostream>

namespace rt_test {
using namespace jq;

inline Move student_move(const State& state,const Rules& rules,const DecisionHistory& history,
                         const OpeningPrior& prior,Rng& rng) {
  const auto mode=simulation_policy("flag-route-belief");
  const auto view=observe(state,state.to_move);
  Move move;
  expect_value(game_scorer(view,rules,mode,&history,&prior).choose(rng,move),"RT prefix has no move");
  return move;
}

inline State swap_hidden_ranks(const State& state,const Observation& view,const DecisionHistory& history,
                               unsigned proof_nodes) {
  for (int a=0;a<kNodes;++a) {
    if (view.seat_at(a)<0 || view.rank_at(a)!=Unknown) continue;
    for (int b=a+1;b<kNodes;++b) {
      if (view.seat_at(b)!=view.seat_at(a) || view.rank_at(b)!=Unknown || state.rank_at[a]==state.rank_at[b]) continue;
      auto alternate=state;
      std::swap(alternate.rank_at[a],alternate.rank_at[b]);
      std::swap(alternate.rank_of[alternate.id_at[a]],alternate.rank_of[alternate.id_at[b]]);
      if (history.check_candidate(view,history.marks(),alternate.rank_at,proof_nodes)==CaptureCompatibility::Consistent)
        return alternate;
    }
  }
  throw std::runtime_error("isolation fixture lacks a publicly compatible hidden identity swap");
}

inline bool verify_swap(int sample,const Rules& rules,const OpeningPrior& prior,const RolloutConfig& config) {
  Rng rng(6810320+sample);
  int8_t layout[kSeats][kPiecesPerSeat]{};
  for (auto& row:layout) generate_layout(row,rng);
  State state;
  init_state(state,layout,sample%kSeats,rules);
  const auto mode=simulation_policy("rt-flag-route-belief",&config);
  DecisionHistory history(state,mode,rules);
  for (int i=0;i<4+sample%8;++i) {
    const State before=state;
    const auto event=step(state,student_move(state,rules,history,prior,rng),rules);
    history.advance(before,state,event,rules);
  }
  const auto left=observe(state,state.to_move);
  const auto alternate=swap_hidden_ranks(state,left,history,config.sampling.proof_nodes);
  const auto right=observe(alternate,alternate.to_move);
  expect_value(state_hash(state)!=state_hash(alternate) && same_observation(left,right),"RT hidden swap setup failed");
  RolloutTrace traces[2];
  Move moves[2];
  const Observation* views[]{&left,&right};
  for (int side=0;side<2;++side) {
    Rng keyed=rng;
    auto scorer=game_scorer(*views[side],rules,mode,&history,&prior);
    scorer.rollout.trace=&traces[side];
    expect_value(scorer.choose(keyed,moves[side]),"RT isolation selected no move");
  }
  expect_value(moves[0]==moves[1] && traces[0].lower==traces[1].lower &&
               traces[0].sampled==traces[1].sampled && traces[0].candidates.size()==traces[1].candidates.size(),
               "RT decision changed under hidden swap");
  return traces[0].sampled>0;
}

inline int isolation(const char* profile,const char* prior_path,const char* config_path) {
  Rules rules;
  std::string error;
  expect_value(parse_rules(read_text(profile),rules,error),"invalid isolation rules");
  const auto prior=load_opening_prior(prior_path);
  expect_value(prior.has_value(),"RT isolation requires prior");
  const auto config=parse_rollout_config(parse_json(read_text(config_path)));
  int sampled=0;
  for (int test=0;test<16;++test) sampled+=verify_swap(test,rules,prior->weights,config);
  expect_value(sampled>0,"RT isolation did not reach final sampling");
  std::cout<<"PASS RT isolation 16/16, final sampling "<<sampled<<"/16\n";
  return 0;
}
}
