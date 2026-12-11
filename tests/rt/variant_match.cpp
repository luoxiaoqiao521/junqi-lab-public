#define main rt_original_match_entry
#include "match.cpp"
#undef main

namespace {
struct Arm {
  std::optional<RolloutConfig> config;
  std::optional<LoadedOpeningPrior> prior;
  SimulationPolicy policy;

  explicit Arm(const Json& spec) {
    const auto config_path=spec.at("config").str(), prior_path=spec.at("prior").str();
    if (config_path!="-") config=parse_rollout_config(parse_json(read_text(config_path)));
    if (prior_path!="-") prior=load_opening_prior(prior_path.c_str());
    expect_value(prior_path=="-" || prior.has_value(),"configured arm prior could not be loaded");
    policy=simulation_policy(spec.at("policy").str(),config ? &*config : nullptr);
    expect_value(!config || policy.rollout,"rollout config supplied to a non-rollout policy");
    expect_value(!policy.rollout || prior,"rollout arm requires an aggregate prior");
  }

  Move select(const Observation& view,const Rules& rules,const DecisionHistory& history,
              Rng& rng,RolloutTrace* trace=nullptr) const {
    auto scorer=game_scorer(view,rules,policy,&history,prior ? &prior->weights : nullptr);
    scorer.rollout.trace=trace;
    Move action;
    expect_value(scorer.choose(rng,action),"configured arm failed to select a legal move");
    return action;
  }
};

struct Branch {
  std::vector<Move> prefix;
  Move forced{};
  unsigned repeat=0;
  bool active=false;

  explicit Branch(const Json& spec) : active(spec.type=='o') {
    if (!active) return;
    for (const auto& move:spec.at("prefix").array) prefix.push_back(arena_move(move));
    forced=arena_move(spec.at("forced"));
    repeat=spec.at("repeat").integer();
    expect_value(prefix.size()<cap,"branch root exceeds the experiment cap");
  }
};

bool flag_zone(int node) {
  const auto& board=Board::get();
  const auto hq=[&](int n){return board.node(n).kind==NodeKind::HQ;};
  const auto& roads=board.road(node);
  return hq(node) || std::any_of(roads.begin(),roads.end(),hq);
}

const char* kind(const Observation& view,Move move) {
  if (view.seat_at(move.to)>=0) {
    const auto rank=view.rank_at(move.to);
    return rank==Flag ? "flag_related" : rank==Unknown ? "hidden_contact" : "known_capture";
  }
  return flag_zone(move.from) || flag_zone(move.to) ? "flag_related" : "quiet";
}

Move compare_at_root(const State& state,const Rules& rules,const Arm& control,const Arm& candidate,
                     const DecisionHistory& before,const DecisionHistory& treatment,Rng& rng) {
  const auto view=observe(state,state.to_move);
  auto shadow_rng=rng;
  const auto old=control.select(view,rules,before,rng);
  RolloutTrace trace;
  const auto start=Clock::now();
  const auto next=candidate.select(view,rules,treatment,shadow_rng,&trace);
  const auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();
  unsigned trials=0;
  for (const auto& tally:trace.candidates) trials+=tally.trials;
  std::cout<<"{\"type\":\"rt\",\"ply\":"<<state.ply<<",\"actor\":"<<view.viewer
           <<",\"ns\":"<<ns<<",\"empty\":"<<trace.empty<<",\"rollouts\":"<<trials
           <<",\"old\":["<<int(old.from)<<','<<int(old.to)<<"],\"new\":["<<int(next.from)<<','<<int(next.to)
           <<"],\"old_type\":\""<<kind(view,old)<<"\",\"new_type\":\""<<kind(view,next)<<"\"}"<<std::endl;
  return old;
}

struct Trial {
  const Rules& rules;
  const Arm& control;
  const Arm& candidate;
  const Arm& partner;
  const Branch& branch;
  int focal;
  bool external, prefix;

  Move move(const State& state,const DecisionHistory& before,const DecisionHistory& treatment,
            const DecisionHistory& companions,Rng& rng) const {
    const auto ply=static_cast<size_t>(state.ply);
    if (branch.active && ply==branch.prefix.size()) {
      expect_value(state.to_move==focal,"forced divergence actor mismatch");
      return branch.forced;
    }
    const bool replay=branch.active && ply<branch.prefix.size();
    if (replay && (state.to_move==focal || !external)) return branch.prefix[ply];
    if (state.to_move!=focal) {
      if (!external) return partner.select(observe(state,state.to_move),rules,companions,rng);
      const auto chosen=external_move(state);
      if (replay) expect_value(chosen==branch.prefix[ply],"different frozen v3 replay choice");
      return chosen;
    }
    if (!branch.active && (!prefix || state.ply<80))
      return compare_at_root(state,rules,control,candidate,before,treatment,rng);
    return control.select(observe(state,focal),rules,before,rng);
  }
};

std::array<Rng,kSeats> keyed_streams(uint64_t key) {
  return {Rng(mix_seed(key,1)),Rng(mix_seed(key,2)),Rng(mix_seed(key,3)),Rng(mix_seed(key,4))};
}

void trial_game(const std::string& raw,const Trial& trial,uint64_t seed) {
  Rng opening(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  uint64_t fingerprint=0;
  for (auto& layout:layouts) {
    generate_layout(layout,opening);
    for (const int rank:layout) fingerprint=mix_seed(fingerprint,rank+1);
  }
  const int first=trial.rules.random_first_seat ? int(opening.below(kSeats)) : 0;
  State state;
  init_state(state,layouts,first,trial.rules);
  DecisionHistory before(state,trial.control.policy,trial.rules);
  DecisionHistory treatment(state,trial.candidate.policy,trial.rules);
  DecisionHistory companions(state,trial.partner.policy,trial.rules);
  arena_referee_init(state,trial.rules,1,raw,"1111");
  auto streams=keyed_streams(seed);
  const auto& branch=trial.branch;
  const auto key=mix_seed(seed,mix_seed(branch.prefix.size(),mix_seed(trial.focal,branch.repeat)));
  EndReason end=EndReason::None;
  while (state.result==Result::Ongoing && state.ply<cap) {
    if (branch.active && static_cast<size_t>(state.ply)==branch.prefix.size()) streams=keyed_streams(key);
    const auto move=trial.move(state,before,treatment,companions,streams[state.to_move]);
    expect_value(is_legal(state,move),"illegal move in divergence trial");
    const State last=state;
    const auto event=step(state,move,trial.rules);
    before.advance(last,state,event,trial.rules);
    if (!branch.active) treatment.advance(last,state,event,trial.rules);
    if (!trial.external) companions.advance(last,state,event,trial.rules);
    end=event.end_reason;
    std::cout<<"{\"type\":\"step\",\"event\":";
    arena_event_json(std::cout,arena_public_event(state.ply,event));
    std::cout<<'}'<<std::endl;
  }
  expect_value(!branch.active || static_cast<size_t>(state.ply)>branch.prefix.size(),"terminal branch prefix");
  const bool capped=state.result==Result::Ongoing;
  std::cout<<"{\"type\":\"end\",\"result\":"<<int(capped ? Result::Truncated : state.result)
           <<",\"plies\":"<<state.ply<<",\"opening\":\""<<fingerprint<<"\",\"end_reason\":\""
           <<(capped ? "fixed-eval-cap" : end_names[int(end)])<<"\"}"<<std::endl;
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==9,"divergence fixture requires a match specification");
    const auto raw=read_text(argv[1]);
    Rules rules;
    std::string error;
    expect_value(parse_rules(raw,rules,error) && !rules.ccw && !rules.marshal_reveals_flag,"expected CW dark profile");
    const auto spec=parse_json(read_text(argv[8]));
    const Arm control(spec.at("control")), candidate(spec.at("candidate")), partner(spec.at("companion"));
    const Branch branch(spec.at("branch"));
    const int focal=std::stoi(argv[3]);
    expect_value(focal>=0 && focal<kSeats,"invalid divergence focal seat");
    trial_game(raw,{rules,control,candidate,partner,branch,focal,std::string(argv[5])=="v3",
                   spec.at("prefix_only").boolean()},std::stoull(argv[2]));
    return 0;
  } catch (const std::exception& error) {
    std::cout<<"{\"type\":\"fault\",\"reason\":"<<quote_json(error.what())<<'}'<<std::endl;
    return 1;
  }
}
