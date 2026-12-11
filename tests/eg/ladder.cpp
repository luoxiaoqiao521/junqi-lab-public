#include "../../sim/arena_protocol.h"
#include "../../sim/opening_prior_file.h"
#include "fixtures.h"
#include "../v3m/native.h"
#include <chrono>

namespace {
using namespace jq;
using namespace jq::endgame_play;
using Clock=std::chrono::steady_clock;

struct Match {
  Rules rules;
  IdentityVisibility visibility;
  SimulationPolicy policy, generator;
  const OpeningPrior& prior;
  Limits limits;
  int focal, prefix;
  bool same_policy, availability;
  bool native_policy, native_generator;
};

struct Label {
  int tier=-1, distance=0, correct=-1;
  int depth=0;
  uint64_t nodes=0;
  int64_t ns=0;
  bool exhausted=false;
};

Label classify(const State& board,const Rules& rules,const Limits& limits,Move move,int count) {
  Label label;
  const auto started=Clock::now();
  if (oracle_eligible(board,rules,count)) {
    review_endgame::EndgameSolver solver(rules,{true,false,limits.oracle_nodes});
    try {
      const auto answer=solver.solve(board);
      const auto played=std::find_if(answer.moves.begin(),answer.moves.end(),
                                     [&](const auto& item){return item.move==move;});
      expect_value(played!=answer.moves.end(),"EG policy move missing from oracle");
      label.tier=0;
      label.distance=answer.distance;
      label.correct=played->value==answer.value;
    } catch (const review_endgame::Inconclusive&) {
      label.exhausted=true;
    }
    label.nodes=solver.nodes();
  } else if (count>review_endgame::oracle_pieces) {
    const auto answer=tactical::analyze(board,rules,{limits.max_distance,limits.tactical_nodes});
    label.nodes=answer.nodes;
    label.depth=answer.depth;
    label.exhausted=answer.budget_exhausted;
    if (proven_win(answer,winner_sign(board))) {
      label.distance=*answer.terminal_distance;
      label.tier=level(label.distance);
      if (label.tier>=0) {
        label.ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-started).count();
        auto child=board;
        step(child,move,rules);
        const auto probe=tactical::analyze(child,rules,{horizon(label.tier)-1,limits.tactical_nodes});
        label.correct=proven_win(probe,winner_sign(board)) ? 1 : probe.budget_exhausted ? -1 : 0;
        return label;
      }
    }
  }
  label.ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-started).count();
  return label;
}

Move public_move(const State& board) {
  const auto turn=seat_decision(board);
  std::cout<<arena_development_turn(turn,{},1)<<std::endl;
  const auto reply=arena_read();
  expect_value(reply.at("episode").integer()==1 && reply.at("ply").integer()==board.ply,"EG stale reply");
  const auto move=arena_move(reply.at("move"));
  expect_value(std::find(turn.actions.begin(),turn.actions.end(),move)!=turn.actions.end(),"EG illegal reply");
  return move;
}

void write_root(const Observation& view,const Match& match,const DecisionHistory& history,Move selected) {
  const int count=live_count(view);
  const bool full=match.visibility==IdentityVisibility::AllIdentities;
  const auto public_board=singleton_board(public_projection(view),history.marks());
  const bool mover_unique=full || public_board.has_value() ||
      singleton_board(view,history.for_actor(view,history.marks())).has_value();
  const auto board=full ? visible_terminal_board(view) : public_board;
  const auto label=board && !match.availability ? classify(*board,match.rules,match.limits,selected,count) : Label{};
  const bool immediate=provable_team_win(view,match.rules,&history.marks()).has_value();
  unsigned active=0;
  for (int seat:view.seats) if (seat>=0) active|=1u<<seat;
  const auto next=next_seat(view.turn,match.rules);
  const auto previous=next_seat(next_seat(next,match.rules),match.rules);
  const unsigned enemies=((active>>next)&1u) | (((active>>previous)&1u)<<1);
  std::cout<<"{\"type\":\"root\",\"ply\":"<<view.ply<<",\"actor\":"<<view.turn<<",\"pieces\":"<<count
           <<",\"public\":"<<bool(public_board)<<",\"mover\":"<<mover_unique<<",\"immediate\":"<<immediate
           <<",\"enemies\":"<<enemies<<",\"active_seats\":"<<active<<",\"revealed\":"<<int(view.revealed_flags)
           <<",\"contact\":"<<(view.seat_at(selected.to)>=0)
           <<",\"tier\":"<<label.tier<<",\"distance\":"<<label.distance<<",\"correct\":"<<label.correct
           <<",\"depth\":"<<label.depth<<",\"nodes\":"<<label.nodes<<",\"ns\":"<<label.ns
           <<",\"exhausted\":"<<label.exhausted
           <<",\"old\":["<<int(selected.from)<<','<<int(selected.to)<<"]}"<<std::endl;
}

Move choose(const Observation& view,const Match& match,SimulationPolicy policy,
            const DecisionHistory& history,Rng& rng) {
  Move selected;
  expect_value(game_scorer(view,match.rules,policy,&history,&match.prior).choose(rng,selected),
               "EG policy found no move");
  return selected;
}

void play(const std::string& raw,const Match& match,uint64_t seed) {
  State board;
  Rng opening(seed), rng(mix_seed(seed,1));
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  uint64_t layout=0;
  for (auto& seat:layouts) {
    generate_layout(seat,opening);
    for (int rank:seat) layout=mix_seed(layout,rank+1);
  }
  const auto first=match.rules.random_first_seat ? static_cast<int>(opening.below(kSeats)) : 0;
  init_state(board,layouts,first,match.rules);
  DecisionHistory history(board,match.policy,match.rules);
  v3m::NativeLineup native(match.native_policy || match.native_generator,match.rules);
  std::optional<DecisionHistory> source_history, public_history;
  if (!match.same_policy) source_history.emplace(board,match.generator,match.rules);
  if (!history.live) public_history.emplace(board,simulation_policy("flag-route-belief"),match.rules);
  if (match.focal>=0) arena_referee_init(board,match.rules,1,raw,"1111");
  while (board.result==Result::Ongoing && (match.focal<0 || board.ply<match.prefix)) {
    const auto view=observe(board,board.to_move,match.visibility);
    Move selected;
    if (match.focal<0 || match.focal==board.to_move) {
      auto scoring_rng=rng;
      selected=match.native_policy ? native.choose(view) : choose(view,match,match.policy,history,scoring_rng);
      expect_value(is_legal(board,selected),"EG measured policy supplied an illegal move");
      write_root(view,match,public_history ? *public_history : history,selected);
      if (match.native_generator && !match.native_policy) selected=native.choose(view);
      else if (source_history) selected=choose(view,match,match.generator,*source_history,rng);
      else rng=scoring_rng;
    } else selected=public_move(board);
    expect_value(is_legal(board,selected),"EG trajectory supplied an illegal move");
    const State previous=board;
    const auto event=step(board,selected,match.rules);
    native.observe(board.ply,event);
    history.advance(previous,board,event,match.rules);
    if (source_history) source_history->advance(previous,board,event,match.rules);
    if (public_history) public_history->advance(previous,board,event,match.rules);
    if (match.focal<0) continue;
    std::cout<<"{\"type\":\"step\",\"event\":";
    arena_event_json(std::cout,arena_public_event(board.ply,event));
    std::cout<<'}'<<std::endl;
  }
  std::cout<<"{\"type\":\"end\",\"plies\":"<<board.ply<<",\"layout\":\""<<layout
           <<"\",\"first\":"<<first<<",\"result\":"<<int(board.result)<<'}'<<std::endl;
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==10 || argc==11,
                 "usage: eg_endgame_ladder RULES OBS PRIOR CONFIG SEED FOCAL POLICY GENERATOR ROLLOUT [MODE]");
    const auto raw=read_text(argv[1]);
    Rules rules;
    std::string error;
    expect_value(parse_rules(raw,rules,error) && !rules.ccw,"EG requires explicit clockwise rules");
    const auto visibility=validate_observation(read_text(argv[2]),rules);
    const auto prior=load_opening_prior(argv[3]);
    const auto config=parse_json(read_text(argv[4]));
    const std::string run_mode=argc==11 ? argv[10] : "--measure";
    const int focal=std::stoi(argv[6]);
    const int prefix=config.at("prefix_plies").integer();
    expect_value(prior && focal>=-1 && focal<kSeats && prefix>0 &&
                 visibility==(focal<0 ? IdentityVisibility::AllIdentities : IdentityVisibility::OwnAndPublic),
                 "EG invalid prior, focal seat or visibility");
    const auto limits=parse_limits(config);
    if (run_mode=="--fixtures") {
      eg_test::proof_controls(rules,limits);
      eg_test::oracle_controls(rules,limits);
      return 0;
    }
    expect_value(run_mode=="--measure" || run_mode=="--availability","EG unknown run mode");
    const std::string policy=argv[7], generator=argv[8], rollout_path=argv[9];
    const bool native_policy=policy==private_policy_name, native_generator=generator==private_policy_name;
    expect_value(focal<0 || policy==generator,"EG focal prefix must play the measured policy");
    expect_value(focal<0 || (!native_policy && !native_generator),"EG v3-native requires full visibility");
    std::optional<RolloutConfig> rollout;
    if (rollout_path!="-") rollout=parse_rollout_config(parse_json(read_text(argv[9])));
    const auto ptr=rollout ? &*rollout : nullptr;
    const Match match{rules,visibility,simulation_policy(native_policy ? "flag-route-belief" : policy,ptr),
                      simulation_policy(native_generator ? "flag-route-belief" : generator,ptr),prior->weights,
                      limits,focal,prefix,policy==generator,run_mode=="--availability",native_policy,native_generator};
    play(raw,match,std::stoull(argv[5]));
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
