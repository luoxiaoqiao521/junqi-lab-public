// Reuse the exact RT referee protocol and scorer in this standalone test executable.
#define main rt_existing_match_entry
#include "match.cpp"
#undef main

namespace {
using SeatStreams=std::array<Rng,kSeats>;

SeatStreams streams(uint64_t key) {
  return {Rng(mix_seed(key,1)),Rng(mix_seed(key,2)),Rng(mix_seed(key,3)),Rng(mix_seed(key,4))};
}

struct Branch {
  std::vector<Move> prefix;
  Move forced{};
  unsigned repeat=0;
};

Branch parse_branch(const char* path) {
  const auto json=parse_json(read_text(path));
  Branch branch;
  for (const auto& move:json.at("prefix").array) branch.prefix.push_back(arena_move(move));
  branch.forced=arena_move(json.at("forced"));
  branch.repeat=static_cast<unsigned>(json.at("repeat").integer());
  expect_value(branch.prefix.size()<cap,"branch root exceeds the experiment cap");
  return branch;
}

Move paired_move(const State& state,const Match& match,const DecisionHistory& history,
                 Rng& rng,const Branch* branch) {
  const auto view=observe(state,state.to_move);
  const auto ply=static_cast<size_t>(state.ply);
  if (branch && ply==branch->prefix.size()) {
    expect_value(state.to_move==match.focal,"branch actor differs from the recorded divergence");
    return branch->forced;
  }
  if (state.to_move!=match.focal) {
    const auto action=external_move(state);
    if (branch && ply<branch->prefix.size())
      expect_value(action==branch->prefix[ply],"frozen v3 replay selected a different prefix move");
    return action;
  }
  if (branch && ply<branch->prefix.size()) return branch->prefix[ply];
  if (!branch) {
    auto shadow_rng=rng;
    write_root(state,view,match,history,evaluate(view,match,history,shadow_rng));
  }
  return choose(view,match,history,student,rng);
}

void paired_play(const std::string& raw,const Match& match,uint64_t seed,const Branch* branch) {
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
  auto rngs=streams(seed);
  const auto branch_key=branch ? mix_seed(seed,mix_seed(branch->prefix.size(),mix_seed(match.focal,branch->repeat))) : 0;
  const auto plan=streams(branch_key);
  EndReason end=EndReason::None;
  while (state.result==Result::Ongoing && state.ply<cap) {
    if (branch && static_cast<size_t>(state.ply)==branch->prefix.size()) rngs=plan;
    const auto move=paired_move(state,match,history,rngs[state.to_move],branch);
    expect_value(is_legal(state,move),"paired continuation selected an illegal move");
    const State before=state;
    const auto event=step(state,move,match.rules);
    history.advance(before,state,event,match.rules);
    end=event.end_reason;
    std::cout<<"{\"type\":\"step\",\"event\":";
    arena_event_json(std::cout,arena_public_event(state.ply,event));
    std::cout<<'}'<<std::endl;
  }
  expect_value(!branch || static_cast<size_t>(state.ply)>branch->prefix.size(),"terminal branch prefix");
  const bool capped=state.result==Result::Ongoing;
  std::cout<<"{\"type\":\"end\",\"result\":"<<int(capped ? Result::Truncated : state.result)
           <<",\"plies\":"<<state.ply<<",\"opening\":\""<<fingerprint<<"\",\"end_reason\":\""
           <<(capped ? "fixed-eval-cap" : end_names[int(end)])<<"\"}"<<std::endl;
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==9,"RT continuation requires a probe mode or branch specification");
    const auto raw=read_text(argv[1]);
    Rules rules;
    std::string error;
    expect_value(parse_rules(raw,rules,error) && !rules.ccw && !rules.marshal_reveals_flag,"expected CW dark profile");
    const auto seed=std::stoull(argv[2]);
    const int focal=std::stoi(argv[3]);
    const auto prior=load_opening_prior(argv[6]);
    expect_value(prior && focal>=0 && focal<kSeats,"invalid continuation setup");
    const auto kind=std::string(argv[8]);
    auto config=parse_rollout_config(parse_json(read_text(argv[7])));
    if (kind=="double") {
      config.attempts_per_world*=2;
      config.sampling.attempts*=2;
    }
    const auto teacher=simulation_policy("rt-flag-route-belief",&config);
    const Match match{rules,prior->weights,teacher,focal,true,false,kind=="double"};
    if (kind=="double") play(raw,match,seed);
    else if (kind=="shadow") paired_play(raw,match,seed,nullptr);
    else {
      const auto branch=parse_branch(argv[8]);
      paired_play(raw,match,seed,&branch);
    }
    return 0;
  } catch (const std::exception& error) {
    std::cout<<"{\"type\":\"fault\",\"reason\":"<<quote_json(error.what())<<'}'<<std::endl;
    return 1;
  }
}
