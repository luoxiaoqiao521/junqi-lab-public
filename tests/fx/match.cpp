#include "../eg/fixtures.h"
#include "../v3m/native.h"
#include "../../sim/arena_protocol.h"
#include "../../sim/replay.h"
#include <chrono>

namespace {
using namespace jq;
using namespace jq::endgame_play;
using Clock=std::chrono::steady_clock;
constexpr auto full=IdentityVisibility::AllIdentities;
const auto heuristic=simulation_policy("heuristic-3-all");

struct Game {
  State state;
  v3m::NativeLineup players;
  EndReason reason=EndReason::None;

  Game(const Rules& rules, uint64_t seed, uint64_t& layout) : players(true,rules) {
    Rng opening(seed);
    int8_t ranks[kSeats][kPiecesPerSeat]{};
    for (auto& seat:ranks) {
      generate_layout(seat,opening);
      for (const auto rank:seat) layout=mix_seed(layout,rank+1);
    }
    const int first=rules.random_first_seat ? int(opening.below(kSeats)) : 0;
    init_state(state,ranks,first,rules);
  }

  Move choose() { return players.choose(observe(state,state.to_move,full)); }

  StepInfo play(Move move,const Rules& rules) {
    expect_value(is_legal(state,move),"FX illegal move");
    const auto event=step(state,move,rules);
    players.observe(state.ply,event);
    reason=event.end_reason;
    return event;
  }
};

struct Proof {
  tactical::Analysis claim;
  int64_t ns;

  bool fires(const State& state) const {
    return proven_win(claim,winner_sign(state)) && claim.move && claim.proof_nodes &&
           !claim.budget_exhausted;
  }
  Move select(const State& state,Move old) const { return fires(state) ? *claim.move : old; }
};

struct Match {
  const Rules& rules;
  tactical::Limits limits;
  bool forcing;

  Proof prove(const State& state,bool fast) const {
    const auto start=Clock::now();
    const auto claim=tactical::analyze(state,rules,limits,{false,false,false,fast});
    return {claim,std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count()};
  }
};

void move_json(Move move) {
  std::cout<<'['<<int(move.from)<<','<<int(move.to)<<']';
}

void result_json(const State& state,EndReason reason) {
  std::cout<<'['<<int(state.result)<<','<<state.ply<<','<<int(reason)<<']';
}

void trace(const State& state,const Proof& proof,Move old) {
  std::cout<<"{\"fired\":"<<proof.fires(state)<<",\"ns\":"<<proof.ns
           <<",\"nodes\":"<<proof.claim.nodes<<",\"exhausted\":"<<proof.claim.budget_exhausted
           <<",\"peak_bytes\":"<<proof.claim.table_peak_bytes<<",\"new\":";
  move_json(proof.select(state,old));
  std::cout<<'}';
}

void finish(Game game,Move move,const Match& match,int focal=-1) {
  game.play(move,match.rules);
  while (game.state.result==Result::Ongoing) {
    move=game.choose();
    if (game.state.to_move==focal)
      move=match.prove(game.state,match.forcing).select(game.state,move);
    game.play(move,match.rules);
  }
  result_json(game.state,game.reason);
}

void heuristic_leg(State state,Move root,const Match& match,uint64_t key) {
  std::array<Rng,kSeats> streams{Rng(mix_seed(key,1)),Rng(mix_seed(key,2)),
                                Rng(mix_seed(key,3)),Rng(mix_seed(key,4))};
  auto event=step(state,root,match.rules);
  while (state.result==Result::Ongoing) {
    const auto view=observe(state,state.to_move,full);
    Move move;
    expect_value(game_scorer(view,match.rules,heuristic,nullptr,nullptr,full)
                 .choose(streams[state.to_move],move) && is_legal(state,move),"FX heuristic move failed");
    event=step(state,move,match.rules);
  }
  result_json(state,event.end_reason);
}

void effect(const Game& game,Move old,Move next,const Match& match,int repeats,uint64_t seed) {
  std::cout<<",\"v3_after\":";
  finish(game,next,match);
  std::cout<<",\"heuristic\":[";
  for (int k=0;k<repeats;++k) {
    if (k) std::cout<<',';
    const auto key=mix_seed(seed,mix_seed(game.state.ply,k));
    std::cout<<'[';
    heuristic_leg(game.state,old,match,key);
    std::cout<<',';
    heuristic_leg(game.state,next,match,key);
    std::cout<<']';
  }
  std::cout<<']';
}

int grade(const State& state,Move move,const Rules& rules,int tier,uint64_t nodes) {
  auto child=state;
  step(child,move,rules);
  const auto probe=tactical::analyze(child,rules,{horizon(tier)-1,nodes});
  return proven_win(probe,winner_sign(state)) ? 1 : probe.budget_exhausted ? -1 : 0;
}

void ladder(const State& state,Move old,Move next,const Match& match,const Json& root,const Json& spec) {
  const auto limits=parse_limits(spec.at("eg_limits"));
  const int tier=root.at("tier").integer();
  const auto board=visible_terminal_board(observe(state,state.to_move,full));
  expect_value(board && (tier==1 || tier==2) && old==arena_move(root.at("old")) &&
               state.to_move==root.at("actor").integer(),"FX frozen ladder prefix drift");
  const auto label=tactical::analyze(*board,match.rules,{limits.max_distance,limits.tactical_nodes});
  expect_value(proven_win(label,winner_sign(*board)) &&
               label.terminal_distance==root.at("distance").integer(),"FX frozen ladder label drift");
  const int before=grade(*board,old,match.rules,tier,limits.tactical_nodes);
  expect_value(before==root.at("correct").integer(),"FX frozen ladder baseline drift");
  std::cout<<",\"tier\":"<<tier<<",\"before\":"<<before<<",\"after\":"
           <<grade(*board,next,match.rules,tier,limits.tactical_nodes);
}

void run(const Match& match,uint64_t seed,const Json& spec) {
  const auto mode=spec.at("mode").str();
  const auto& targets=spec.at("targets").array;
  const int repeats=spec.at("repeats").integer();
  uint64_t layout=0;
  Game game(match.rules,seed,layout);
  const int first=game.state.to_move;
  size_t index=0;
  unsigned changed_seats=0;
  while (game.state.result==Result::Ongoing) {
    const auto& state=game.state;
    const auto old=game.choose();
    const bool target=index<targets.size() && targets[index].at("ply").integer()==state.ply;
    const bool searched=mode=="pilot" || mode=="divergence" || mode=="smoke" || target ||
                        (mode=="whole" && !(changed_seats&(1u<<state.to_move)));
    Move next=old;
    if (searched) {
      std::array<Proof,2> probes{};
      if (mode=="pilot") {
        const bool fast=(seed+state.ply)%2!=0;
        probes[fast]=match.prove(state,fast);
        probes[!fast]=match.prove(state,!fast);
      } else probes[match.forcing]=match.prove(state,match.forcing);
      const auto& proof=probes[match.forcing];
      next=proof.select(state,old);
      if (mode!="whole" || !(next==old)) {
        std::cout<<"{\"ply\":"<<state.ply<<",\"actor\":"<<int(state.to_move)<<",\"old\":";
        move_json(old);
        std::cout<<",\"proof\":";
        trace(state,proof,old);
        if (mode=="pilot") {
          std::cout<<",\"other\":";
          trace(state,probes[!match.forcing],old);
        }
        if (mode=="ladder") ladder(state,old,next,match,targets[index++],spec);
        if (mode=="divergence" && !(old==next)) effect(game,old,next,match,repeats,seed);
        if (mode=="whole") {
          changed_seats|=1u<<state.to_move;
          std::cout<<",\"whole_after\":";
          finish(game,next,match,state.to_move);
        }
        std::cout<<"}\n";
      }
    }
    game.play(mode=="smoke" ? next : old,match.rules);
    if (mode=="ladder" && index==targets.size()) break;
  }
  expect_value(index==targets.size(),"FX did not reach all frozen targets");
  std::cout<<"{\"layout\":\""<<layout<<"\",\"first\":"<<first<<",\"end\":";
  result_json(game.state,game.reason);
  std::cout<<"}\n";
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==4,"usage: fx RULES SEED SPEC");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error) && !rules.ccw && !rules.marshal_reveals_flag,
                 "FX requires the CW no-reveal profile");
    const auto spec=parse_json(read_text(argv[3]));
    const int nodes=spec.at("nodes").integer();
    expect_value(spec.at("depth").integer()==5 && nodes==250000,"invalid FX proof limits");
    const Match match{rules,{5,static_cast<uint64_t>(nodes)},spec.at("forcing_first").boolean()};
    if (spec.at("mode").str()=="controls") eg_test::proof_controls(rules,{50000,match.limits.nodes,5});
    else run(match,std::stoull(argv[2]),spec);
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
