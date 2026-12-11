#pragma once
#include "public_reply_history.h"
#include "visible_terminal.h"
#include "../belief/world_sampler.h"
#include "../core/json.h"

namespace jq {

struct RolloutConfig {
  WorldSampling sampling;
  unsigned screen_worlds, attempts_per_world;
  unsigned repeats;
  int horizon;
};

inline RolloutConfig parse_rollout_config(const Json& json) {
  expect_value(json.at("schema").str()=="rollout-teacher-v2" &&
               json.at("behaviour").str()=="uniform" && json.at("sequential_halving").boolean() &&
               json.at("confidence_milli").integer()==1645,
               "invalid rollout teacher schema or mode");
  expect_value(json.object.size()==10,"unexpected rollout configuration field");
  const auto positive=[&](const char* key,int max) {
    const int n=json.at(key).integer();
    expect_value(n>0 && n<=max,"rollout teacher budget out of range");
    return static_cast<unsigned>(n);
  };
  const auto worlds=positive("worlds",32), multiplier=positive("attempts_per_world",32);
  return {{worlds,worlds*multiplier,positive("proof_nodes",1000000)},positive("screen_worlds",32),multiplier,
           positive("repeats",64),static_cast<int>(positive("horizon",3000))};
}

struct RolloutCandidate {
  Move move;
  unsigned points=0, truncated=0, trials=0, round=0;
};

struct RolloutSample {
  unsigned sampled=0, distinct=0, attempts=0, rejected=0, unresolved=0, failed_fill=0;
  bool exact=false, empty=false, forced=false;
};

struct RolloutTrace : RolloutSample {
  std::vector<RolloutCandidate> candidates;
  std::vector<RolloutSample> screening;
  double difference=0, lower=-1, effective_worlds=0;
  bool stayed=false;
};

namespace rollout_detail {
struct World {
  Observation view;
  unsigned occurrences=1;
};

inline std::vector<World> sample(const Observation& view,const PublicEvidenceHistory& history,
                                 const OpeningPrior& prior,const BehaviourHistory& behaviour,Rng rng,
                                 WorldSampling limits,RolloutSample& trace) {
  const auto hidden=[&](int node){return view.seat_at(node)>=0 && view.rank_at(node)==Unknown;};
  unsigned hidden_seats=0;
  for (int node=0;node<kNodes;++node) if (hidden(node)) hidden_seats|=1u<<view.seat_at(node);
  if (!hidden_seats) {
    trace.exact=true;
    trace.sampled=trace.distinct=1;
    return {{view}};
  }
  static const BehaviourLikelihood uniform=[] {
    BehaviourLikelihood likelihood;
    for (auto& row:likelihood) row.fill(1);
    return likelihood;
  }();
  const BehaviourEvidence evidence{behaviour,uniform};
  const auto marks=history.for_actor(view,history.marks());
  std::vector<world_sampler_detail::SeatSampler> seats;
  for (int seat=0;seat<kSeats;++seat)
    if (hidden_seats&(1u<<seat)) seats.emplace_back(view,marks,seat,prior,evidence);
  std::vector<World> worlds;
  for (unsigned attempt=0;attempt<limits.attempts && trace.sampled<limits.worlds;++attempt) {
    ++trace.attempts;
    auto hypothesis=view;
    if (!std::all_of(seats.begin(),seats.end(),[&](const auto& seat) {
      return seat.fill(hypothesis,marks,prior,evidence,rng);
    })) { ++trace.failed_fill; continue; }
    const auto proof=history.check_candidate(view,history.marks(),hypothesis.ranks,limits.proof_nodes);
    if (proof==CaptureCompatibility::Unresolved) { ++trace.unresolved; continue; }
    if (proof==CaptureCompatibility::Contradicted) { ++trace.rejected; continue; }
    ++trace.sampled;
    const auto found=std::find_if(worlds.begin(),worlds.end(),[&](const World& world) {
      return same_observation(hypothesis,world.view);
    });
    if (found==worlds.end()) worlds.push_back({hypothesis});
    else ++found->occurrences;
  }
  trace.distinct=static_cast<unsigned>(worlds.size());
  trace.empty=worlds.empty();
  return worlds;
}

template<class History,class Continue>
Result continue_game(const Observation& world,Move move,const Rules& rules,const History& prefix,
                     uint64_t seed,int horizon,Continue&& next) {
  auto reconstructed=visible_terminal_board(world);
  expect_value(reconstructed.has_value(),"cannot reconstruct sampled decision");
  State state=*reconstructed;
  for (int seat=0;seat<kSeats;++seat) state.flag_revealed[seat]=(world.revealed_flags&(1u<<seat))!=0;
  auto history=prefix;
  history.behaviour.reset();
  for (int ply=0;ply<horizon;++ply) {
    const State before=state;
    const auto event=step(state,move,rules);
    if (state.result!=Result::Ongoing) return state.result;
    if (ply+1==horizon) break;
    history.advance(before,state,event,rules);
    const auto view=observe(state,state.to_move);
    Rng rng(mix_seed(mix_seed(seed,static_cast<uint64_t>(state.ply)),static_cast<uint64_t>(state.to_move)));
    expect_value(next(view,history,rng,move),"rollout continuation has no move");
  }
  return Result::Truncated;
}

struct Round {
  std::vector<World> worlds;
  uint64_t seed;
  unsigned repeats, index;
};

struct Evaluation {
  RolloutCandidate tally;
  std::vector<int> world_points;
};

template<class Play>
Evaluation evaluate(const Round& round,Move move,Result win,Play&& play) {
  Evaluation result{{move,0,0,0,round.index},{}};
  for (size_t index=0;index<round.worlds.size();++index) {
    const auto& world=round.worlds[index];
    int points=0;
    result.tally.trials+=world.occurrences*round.repeats;
    for (unsigned repeat=0;repeat<round.repeats;++repeat) {
      const auto trial_key=mix_seed(mix_seed(round.seed,index),repeat);
      const auto outcome=play(world.view,move,trial_key);
      if (outcome==Result::Truncated) result.tally.truncated+=world.occurrences;
      if (outcome==win) points+=2;
      if (outcome==Result::Draw) ++points;
    }
    result.tally.points+=static_cast<unsigned>(points)*world.occurrences;
    result.world_points.push_back(points);
  }
  return result;
}

inline double critical_value(double effective_worlds) {
  // Upper-rounded one-sided 95% Student t quantiles for 1-29 degrees of freedom.
  constexpr double t[]{6.314,2.921,2.354,2.132,2.016,1.944,1.895,1.860,1.834,1.813,
                       1.796,1.783,1.771,1.762,1.754,1.746,1.740,1.735,1.730,1.725,
                       1.721,1.718,1.714,1.711,1.709,1.706,1.704,1.702,1.700};
  const auto df=static_cast<unsigned>(effective_worlds-1);
  return df>=1 && df<=29 ? t[df-1] : 1.645;
}

inline void paired_bound(const Round& round,const Evaluation& baseline,const Evaluation& challenger,RolloutTrace& trace) {
  double weight=0, squared_weight=0, sum=0, squares=0;
  for (size_t index=0;index<round.worlds.size();++index) {
    const double w=round.worlds[index].occurrences;
    const double delta=(challenger.world_points[index]-baseline.world_points[index])/(2.0*round.repeats);
    weight+=w;
    squared_weight+=w*w;
    sum+=w*delta;
    squares+=w*delta*delta;
  }
  trace.difference=sum/weight;
  trace.effective_worlds=weight*weight/squared_weight;
  // One independent world gives no estimate of between-world uncertainty.
  if (trace.effective_worlds<2) return;
  const double variance=std::max(0.0,squares-sum*trace.difference)/(weight-squared_weight/weight);
  trace.lower=trace.difference-critical_value(trace.effective_worlds)*std::sqrt(variance/trace.effective_worlds);
}

template<class Run,class Score>
bool screen(const Round& round,Move baseline,std::vector<Move>& challengers,RolloutTrace& trace,Run&& run,Score&& score) {
  if (round.worlds.empty()) return false;
  const auto control=run(round,baseline).tally;
  trace.candidates.push_back(control);
  std::vector<RolloutCandidate> ranked;
  for (const auto move:challengers) ranked.push_back(run(round,move).tally);
  trace.candidates.insert(trace.candidates.end(),ranked.begin(),ranked.end());
  std::stable_sort(ranked.begin(),ranked.end(),[&](const auto& a,const auto& b) {
    // The paired control is common to every challenger in this round.
    return a.points==b.points ? score(a.move)>score(b.move) : a.points>b.points;
  });
  challengers.resize((challengers.size()+1)/2);
  for (size_t i=0;i<challengers.size();++i) challengers[i]=ranked[i].move;
  return true;
}
}

struct RolloutTeacherHook {
  const RolloutConfig* config=nullptr;
  RolloutTrace* trace=nullptr;

  template<class History,class Continue,class Score>
  bool select(const Observation& view,const Rules& rules,const OpeningPrior* prior,const History& history,
              const std::vector<Move>& moves,Rng& rng,Move& selected,Continue&& next,Score&& score) const {
    RolloutTrace local;
    auto& record=trace ? *trace : local;
    record={};
    const auto root=mix_seed(mix_seed(rng.s,static_cast<uint64_t>(view.ply)),static_cast<uint64_t>(view.turn));
    if (!preferred_move(moves,rng,selected,score)) return false;
    record.stayed=true;
    if (moves.size()<2) {
      record.forced=true;
      return true;
    }
    expect_value(view.match==MatchKind::FourSeats && history.behaviour && prior,"missing four-dark rollout inputs");
    auto challengers=moves;
    challengers.erase(std::find(challengers.begin(),challengers.end(),selected));
    const auto win=view.team(view.viewer)==0 ? Result::Team0Wins : Result::Team1Wins;
    const auto play=[&](const Observation& world,Move move,uint64_t trial_key) {
      return rollout_detail::continue_game(world,move,rules,history,trial_key,config->horizon,next);
    };
    const auto run=[&](const rollout_detail::Round& round,Move move) {
      return rollout_detail::evaluate(round,move,win,play);
    };
    const auto sample_round=[&](unsigned index,unsigned worlds,unsigned repeats,RolloutSample& sample) {
      const auto round_key=mix_seed(root,index);
      const WorldSampling limits{worlds,worlds*config->attempts_per_world,config->sampling.proof_nodes};
      return rollout_detail::Round{rollout_detail::sample(view,history,*prior,*history.behaviour,
                                  Rng(mix_seed(round_key,0x5254)),limits,sample),mix_seed(round_key,0x706c6179),repeats,index};
    };
    unsigned index=0;
    if (challengers.size()>1) {
      auto round=sample_round(index,config->screen_worlds,1,record.screening.emplace_back());
      while (challengers.size()>1) {
        round.index=index++;
        if (!rollout_detail::screen(round,selected,challengers,record,run,score)) {
          record.empty=true;
          return true;
        }
        round.seed=mix_seed(round.seed,index);
      }
    }
    const auto final=sample_round(index,config->sampling.worlds,config->repeats,record);
    if (record.empty) return true;
    const auto baseline=run(final,selected), challenger=run(final,challengers.front());
    record.candidates.push_back(baseline.tally);
    record.candidates.push_back(challenger.tally);
    rollout_detail::paired_bound(final,baseline,challenger,record);
    if (record.lower>0) { selected=challengers.front(); record.stayed=false; }
    return true;
  }
};
}
