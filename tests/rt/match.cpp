#include "../../sim/arena_protocol.h"
#include "../../sim/opening_prior_file.h"
#include <chrono>
#include "isolation.h"

using namespace jq;
namespace {
using Clock=std::chrono::steady_clock;
constexpr int cap=400;
const auto student=simulation_policy("flag-route-belief");

struct Match {
  Rules rules;
  const OpeningPrior& prior;
  SimulationPolicy focal_mode;
  int focal;
  bool external, probe, prefix;
};

struct Root {
  RolloutTrace trace;
  Move old{}, chosen{};
  int64_t ns=0;
};

Move external_move(const State& state) {
  const auto turn=seat_decision(state);
  std::cout<<arena_development_turn(turn,{},1)<<std::endl;
  const auto act=arena_read();
  expect_value(act.at("episode").integer()==1 && act.at("ply").integer()==state.ply,"stale external move");
  const auto move=arena_move(act.at("move"));
  expect_value(std::find(turn.actions.begin(),turn.actions.end(),move)!=turn.actions.end(),"illegal external move");
  return move;
}

Move choose(const Observation& view,const Match& match,const DecisionHistory& history,SimulationPolicy mode,
            Rng& rng,RolloutTrace* record=nullptr) {
  auto scorer=game_scorer(view,match.rules,mode,&history,&match.prior);
  scorer.rollout.trace=record;
  Move move;
  expect_value(scorer.choose(rng,move),"no native policy move");
  return move;
}

Root evaluate(const Observation& view,const Match& match,const DecisionHistory& history,Rng& rng) {
  Root root;
  auto baseline_rng=rng;
  root.old=choose(view,match,history,student,baseline_rng);
  const auto start=Clock::now();
  root.chosen=choose(view,match,history,match.focal_mode,rng,&root.trace);
  root.ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();
  return root;
}

void write_root(const State& truth,const Observation& view,const Match& match,const DecisionHistory& history,
                const Root& root) {
  const auto& trace=root.trace;
  // Referee-only check, after selection. The sampled policy has no access to the true ranks.
  int cover=-1;
  if (match.probe && (trace.empty || trace.sampled>0)) {
    const auto proof=trace.exact ? CaptureCompatibility::Consistent :
        history.check_candidate(view,history.marks(),truth.rank_at,match.focal_mode.rollout->sampling.proof_nodes);
    cover=proof==CaptureCompatibility::Consistent ? 1 : proof==CaptureCompatibility::Contradicted ? 0 : 2;
  }
  std::cout<<"{\"type\":\"rt\",\"ply\":"<<view.ply<<",\"actor\":"<<view.viewer
           <<",\"ns\":"<<root.ns<<",\"empty\":"<<trace.empty<<",\"forced\":"<<trace.forced<<",\"exact\":"<<trace.exact
           <<",\"sampled\":"<<trace.sampled<<",\"distinct\":"<<trace.distinct
           <<",\"attempts\":"<<trace.attempts<<",\"rejected\":"<<trace.rejected<<",\"unresolved\":"<<trace.unresolved
           <<",\"failed_fill\":"<<trace.failed_fill<<",\"difference\":"<<trace.difference<<",\"lower\":"<<trace.lower
           <<",\"effective_worlds\":"<<trace.effective_worlds<<",\"screening\":[";
  bool comma=false;
  for (const auto& round:trace.screening) {
    std::cout<<(comma?",":"")<<'['<<round.sampled<<','<<round.distinct<<','<<round.attempts<<','<<round.rejected
             <<','<<round.unresolved<<','<<round.failed_fill<<','<<round.exact<<']';
    comma=true;
  }
  std::cout<<']'
           <<",\"old\":["<<int(root.old.from)<<','<<int(root.old.to)<<"],\"new\":["
           <<int(root.chosen.from)<<','<<int(root.chosen.to)<<"],\"truth_proof\":"<<cover<<",\"candidates\":[";
  comma=false;
  for (const auto& candidate:trace.candidates) {
    std::cout<<(comma?",":"")<<'['<<int(candidate.move.from)<<','<<int(candidate.move.to)<<','
             <<candidate.points<<','<<candidate.truncated<<','<<candidate.trials<<','<<candidate.round
             <<','<<(candidate.truncated*20>candidate.trials)<<']';
    comma=true;
  }
  std::cout<<"]}"<<std::endl;
}

Move match_move(const State& state,const Match& match,const DecisionHistory& history,Rng& rng) {
  const auto view=observe(state,state.to_move);
  if (match.probe) {
    if (match.focal_mode.rollout && state.ply%20==match.focal) {
      auto probe_rng=rng;
      write_root(state,view,match,history,evaluate(view,match,history,probe_rng));
    }
    return choose(view,match,history,student,rng);
  }
  if (state.to_move!=match.focal)
    return match.external ? external_move(state) : choose(view,match,history,student,rng);
  if (!match.focal_mode.rollout) return choose(view,match,history,student,rng);
  if (match.prefix) {
    if (state.ply<80) {
      auto probe_rng=rng;
      write_root(state,view,match,history,evaluate(view,match,history,probe_rng));
    }
    return choose(view,match,history,student,rng);
  }
  const auto root=evaluate(view,match,history,rng);
  write_root(state,view,match,history,root);
  return root.chosen;
}

void play(const std::string& raw,const Match& match,uint64_t seed) {
  Rng opening(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  uint64_t fingerprint=0;
  for (auto& layout:layouts) {
    generate_layout(layout,opening);
    for (const int rank:layout) fingerprint=mix_seed(fingerprint,rank+1);
  }
  const int first=match.rules.random_first_seat ? int(opening.below(kSeats)) : 0;
  State state;
  init_state(state,layouts,first,match.rules);
  DecisionHistory history(state,match.focal_mode,match.rules);
  arena_referee_init(state,match.rules,1,raw,"1111");
  std::array<Rng,kSeats> rngs{Rng(mix_seed(seed,1)),Rng(mix_seed(seed,2)),Rng(mix_seed(seed,3)),Rng(mix_seed(seed,4))};
  EndReason end=EndReason::None;
  while (state.result==Result::Ongoing && state.ply<cap) {
    const auto move=match_move(state,match,history,rngs[state.to_move]);
    expect_value(is_legal(state,move),"native choice was illegal");
    const State before=state;
    const auto event=step(state,move,match.rules);
    history.advance(before,state,event,match.rules);
    end=event.end_reason;
    std::cout<<"{\"type\":\"step\",\"event\":";
    arena_event_json(std::cout,arena_public_event(state.ply,event));
    std::cout<<'}'<<std::endl;
  }
  const bool capped=state.result==Result::Ongoing;
  std::cout<<"{\"type\":\"end\",\"result\":"<<int(capped ? Result::Truncated : state.result)
           <<",\"plies\":"<<state.ply<<",\"opening\":\""<<fingerprint<<"\",\"end_reason\":\""
           <<(capped ? "fixed-eval-cap" : end_names[int(end)])<<"\"}"<<std::endl;
}
}

int main(int argc,char** argv) {
  try {
    if (argc==5 && std::string(argv[1])=="--isolation") return rt_test::isolation(argv[2],argv[3],argv[4]);
    expect_value(argc==8,"usage: rt_rollout_teacher RULES SEED FOCAL POLICY COMPANIONS PRIOR RT_CONFIG");
    const auto raw=read_text(argv[1]);
    Rules rules;
    std::string error;
    expect_value(parse_rules(raw,rules,error),"invalid RT rules");
    const int focal=std::stoi(argv[3]);
    const std::string policy=argv[4], companions=argv[5];
    const bool prefix=companions=="v3-prefix";
    expect_value(focal>=0 && focal<kSeats && (companions=="v3" || companions=="t1" || companions=="probe" || prefix),
                 "invalid RT match assignment");
    const auto prior=load_opening_prior(argv[6]);
    expect_value(prior.has_value(),"RT requires a prior");
    const std::string config_path=argv[7];
    std::optional<RolloutConfig> config;
    if (config_path!="-") config=parse_rollout_config(parse_json(read_text(config_path)));
    expect_value((policy=="flag-route-belief" && !config) ||
                 (policy=="rt-flag-route-belief" && config),"invalid RT policy/config pair");
    const auto mode=simulation_policy(policy,config ? &*config : nullptr);
    play(raw,{rules,prior->weights,mode,focal,companions=="v3" || prefix,companions=="probe",prefix},
         std::stoull(argv[2]));
    return 0;
  } catch (const std::exception& error) {
    std::cout<<"{\"type\":\"fault\",\"reason\":"<<quote_json(error.what())<<'}'<<std::endl;
    return 1;
  }
}
