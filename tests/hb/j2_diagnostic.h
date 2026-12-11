#pragma once
#include "../d1/diagnostic.h"
#include "../../sim/decision.h"

namespace jq::bl::hb {

struct TraceStep {
  Observation view;
  Move move;
  StepInfo event;
};

inline bool same_settlement(const StepInfo& a,const StepInfo& b) {
  return a.seat==b.seat && a.outcome==b.outcome && a.revealed_mask==b.revealed_mask &&
         a.eliminated_mask==b.eliminated_mask && a.skipped_mask==b.skipped_mask;
}

struct Variation {
  StepInfo first;
  std::vector<TraceStep> later;
  bool complete=false;
};

inline Variation principal_variation(State world,Move root,const Rules& rules,tactical::Limits limits,
                                     tactical::Analysis analysis) {
  Variation result{step(world,root,rules),{},false};
  for (;world.result==Result::Ongoing;analysis=tactical::analyze(world,rules,limits)) {
    if (analysis.budget_exhausted || !analysis.move || analysis.depth<=0) return result;
    const auto view=observe(world,world.to_move);
    const auto next=*analysis.move;
    result.later.push_back({view,next,step(world,next,rules)});
    limits.depth=analysis.depth-1;
    if (!limits.depth) break;
  }
  result.complete=world.result!=Result::Ongoing && world.result!=Result::Truncated;
  return result;
}

using Counts=std::array<int,8>;
enum Count { Roots, Engaged, Multiworld, BestDiffers, ComparablePV, PVDiffers, SameViewPV, PrivatePVDiffers };

inline void compare_pv(const std::vector<Variation>& lines,Counts& counts) {
  if (std::any_of(lines.begin(),lines.end(),[](const auto& line){return !line.complete;})) return;
  ++counts[ComparablePV];
  bool differs=false, private_differs=false, comparable=false;
  for (size_t left=0;left<lines.size();++left) for (size_t right=left+1;right<lines.size();++right) {
    const auto& a=lines[left];
    const auto& b=lines[right];
    bool shared=same_settlement(a.first,b.first);
    differs|=a.later.size()!=b.later.size();
    for (size_t i=0;i<std::min(a.later.size(),b.later.size());++i) {
      const auto& x=a.later[i];
      const auto& y=b.later[i];
      const bool equal=same_observation(x.view,y.view);
      comparable|=shared && equal;
      const bool changed=!(x.move==y.move);
      differs|=changed;
      private_differs|=shared && equal && changed;
      shared&=!changed && same_settlement(x.event,y.event);
    }
  }
  counts[PVDiffers]+=differs;
  counts[SameViewPV]+=comparable;
  counts[PrivatePVDiffers]+=private_differs;
}

inline std::vector<State> active_worlds(const DecisionScorer& scorer,const DecisionHistory& history,
                                       const SearchPlayerConfig& config,Rng rng,size_t fold,
                                       size_t candidates,tactical::Limits& limits) {
  const auto& view=scorer.view;
  const auto checkpoint=static_cast<size_t>(std::clamp(view.ply/40-1,0,3));
  const BehaviourEvidence bb{*history.behaviour,config.models[fold][checkpoint]};
  const auto hypotheses=sample_public_worlds(view,history.marks(),history,*scorer.prior,bb,
                                              Rng(mix_seed(rng.s,20261208)),config.sampling);
  bool active=false;
  std::vector<State> worlds;
  for (const auto& hypothesis:hypotheses) {
    auto board=visible_terminal_board(hypothesis).value();
    const auto screen=tactical::analyze(board,scorer.rules,config.screening);
    limits.nodes-=screen.nodes;
    active=active || screen.value!=0 || search_flag_contact(board);
    worlds.push_back(board);
  }
  if (!active || worlds.empty()) return {};
  limits.nodes/=worlds.size()*candidates;
  return limits.nodes ? worlds : std::vector<State>{};
}

inline size_t preferred(const DecisionScorer& scorer,Rng rng,const std::vector<Move>& moves,
                        const std::vector<int>& scores) {
  const int best=*std::max_element(scores.begin(),scores.end());
  std::vector<Move> ties;
  for (size_t i=0;i<moves.size();++i) if (scores[i]==best) ties.push_back(moves[i]);
  Move selected;
  expect_value(preferred_move(ties,rng,selected,[&](Move move){return scorer.score(move).total();}),
               "HB J2 diagnostic missing best action");
  return static_cast<size_t>(std::find(moves.begin(),moves.end(),selected)-moves.begin());
}

inline void inspect(const DecisionScorer& scorer,const DecisionHistory& history,uint64_t rng_seed,
                    size_t fold,Counts& counts) {
  ++counts[Roots];
  const auto& config=*scorer.search.config;
  if (provable_team_win(scorer.view,scorer.rules,scorer.evidence)) return;
  std::vector<Move> moves;
  scorer.candidates(moves);
  retain_best_risk(scorer.view,scorer.rules,moves);
  if (moves.empty()) return;
  const Rng rng(rng_seed);
  auto limits=config.followup;
  const auto worlds=active_worlds(scorer,history,config,rng,fold,moves.size(),limits);
  if (worlds.empty()) return;
  ++counts[Engaged];
  if (worlds.size()<2 || std::all_of(worlds.begin()+1,worlds.end(),[&](const State& world) {
        return std::equal(std::begin(world.rank_at),std::end(world.rank_at),std::begin(worlds.front().rank_at));
      })) return;
  ++counts[Multiworld];
  std::vector<int> totals(moves.size());
  std::vector<std::vector<tactical::Analysis>> values;
  std::vector<size_t> best_moves;
  const int sign=scorer.view.team(scorer.view.viewer)==0?1:-1;
  for (const auto& world:worlds) {
    std::vector<int> scores;
    std::vector<tactical::Analysis> evaluated;
    for (const auto move:moves) {
      auto after=world;
      step(after,move,scorer.rules);
      evaluated.push_back(tactical::analyze(after,scorer.rules,limits));
      scores.push_back(sign*evaluated.back().value);
    }
    for (size_t i=0;i<totals.size();++i) totals[i]+=scores[i];
    best_moves.push_back(preferred(scorer,rng,moves,scores));
    values.push_back(std::move(evaluated));
  }
  counts[BestDiffers]+=std::any_of(best_moves.begin()+1,best_moves.end(),[&](size_t choice) {
    return choice!=best_moves.front();
  });
  const auto chosen=preferred(scorer,rng,moves,totals);
  std::vector<Variation> lines;
  for (size_t i=0;i<worlds.size();++i)
    lines.push_back(principal_variation(worlds[i],moves[chosen],scorer.rules,limits,values[i][chosen]));
  compare_pv(lines,counts);
}

inline Counts diagnose(const d1::Game& replay,const Rules& rules,const OpeningPrior& prior,
                       int game,size_t fold,const std::vector<int>& roots,uint64_t seed,
                       const State* archive_opening=nullptr) {
  Counts counts{};
  const auto mode=simulation_policy("flag-route-search");
  auto history=decision_history(archive_opening?*archive_opening:replay.frames.front(),mode,rules);
  if (archive_opening) {
    history->after_control(replay.frames.front());
    if (history->terminal) history->terminal->after_control(replay.frames.front());
  }
  for (size_t i=0;i<replay.events.size();++i) {
    const auto& state=replay.frames[i];
    if (std::binary_search(roots.begin(),roots.end(),state.ply)) {
      const auto view=observe(state,state.to_move);
      const auto scorer=game_scorer(view,rules,mode,&*history,&prior);
      const auto stream=mix_seed(seed,mix_seed(static_cast<uint64_t>(game),static_cast<uint64_t>(state.ply)));
      inspect(scorer,*history,stream,fold,counts);
    }
    if (i<static_cast<size_t>(roots.back())) history->advance(state,replay.frames[i+1],replay.events[i],rules);
  }
  expect_value(counts[Roots]==static_cast<int>(roots.size()),"HB J2 roots differ from frozen replay");
  return counts;
}

}
