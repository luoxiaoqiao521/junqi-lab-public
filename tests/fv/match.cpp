#include "../eg/fixtures.h"
#include "../../sim/arena_protocol.h"
#include "../../sim/opening_prior_file.h"

namespace {
using namespace jq;
using namespace jq::endgame_play;

const auto t1=simulation_policy("flag-route-belief");
const auto candidate=simulation_policy("flag-route-belief-proof");
const auto heuristic=simulation_policy("heuristic-3-all");
constexpr auto full=IdentityVisibility::AllIdentities;

std::array<Rng,kSeats> streams(uint64_t key) {
  return {Rng(mix_seed(key,1)),Rng(mix_seed(key,2)),Rng(mix_seed(key,3)),Rng(mix_seed(key,4))};
}

Move select_move(const Observation& view,const Rules& rules,SimulationPolicy policy,
                 const DecisionHistory& history,const OpeningPrior& prior,Rng& rng,
                 IdentityVisibility visibility=full,TacticalProofTrace* trace=nullptr) {
  auto scorer=game_scorer(view,rules,policy,&history,&prior,visibility);
  scorer.proof_trace=trace;
  Move move;
  expect_value(scorer.choose(rng,move),"FV policy failed to select a move");
  return move;
}

void move_json(Move move) {
  std::cout<<'['<<int(move.from)<<','<<int(move.to)<<']';
}

StepInfo apply_move(State& state,DecisionHistory& history,Move move,const Rules& rules) {
  expect_value(is_legal(state,move),"illegal FV move");
  const auto before=state;
  const auto event=step(state,move,rules);
  history.advance(before,state,event,rules);
  return event;
}

void continuation(State state,DecisionHistory history,Move move,const Rules& rules,const OpeningPrior& prior,
                  SimulationPolicy policy,uint64_t key,int cap) {
  auto random=streams(key);
  auto event=apply_move(state,history,move,rules);
  while (state.result==Result::Ongoing && state.ply<cap) {
    const auto action=select_move(observe(state,state.to_move,full),rules,policy,history,prior,random[state.to_move]);
    event=apply_move(state,history,action,rules);
  }
  const bool capped=state.result==Result::Ongoing;
  std::cout<<"{\"result\":"<<int(capped ? Result::Truncated : state.result)
           <<",\"end_reason\":\""<<(capped ? "fixed-eval-cap" : end_names[int(event.end_reason)])
           <<"\",\"plies\":"<<state.ply<<'}';
}

int grade(const State& root,Move move,const Rules& rules,int tier,const Limits& limits) {
  auto next=root;
  step(next,move,rules);
  const auto result=tactical::analyze(next,rules,{horizon(tier)-1,limits.tactical_nodes});
  return proven_win(result,winner_sign(root)) ? 1 : result.budget_exhausted ? -1 : 0;
}

void evaluate(const State& state,const DecisionHistory& history,Move old,const Rules& rules,
              const OpeningPrior& prior,Rng shadow,uint64_t rng_after,uint64_t seed,const Json& spec,const Json* target) {
  const auto view=observe(state,state.to_move,full);
  const auto mode=spec.at("mode").str();
  if (target) {
    expect_value(target->at("actor").integer()==state.to_move && arena_move(target->at("old"))==old,
                 "FV prefix drifted from recorded actor or move");
  }
  TacticalProofTrace trace;
  const auto next=mode=="effect" ? arena_move(target->at("new")) :
      select_move(view,rules,candidate,history,prior,shadow,full,&trace);
  expect_value(is_legal(state,next),"FV candidate move is illegal");
  const auto& proof=trace.analysis;
  const bool fired=proven_win(proof,winner_sign(state));
  if (mode!="effect" && fired)
    expect_value(proof.proof_nodes>0 && proof.move==next && !proof.budget_exhausted,
                 "FV selected a move without a complete independent proof");
  if (mode!="effect" && !fired)
    expect_value(old==next && shadow.s==rng_after,"FV changed a fallback move or random stream");
  std::cout<<"{\"type\":\"root\",\"ply\":"<<state.ply<<",\"actor\":"<<int(state.to_move)<<",\"old\":";
  move_json(old);
  std::cout<<",\"new\":";
  move_json(next);
  if (mode=="eg") {
    const auto limits=parse_limits(spec.at("eg_limits"));
    const int tier=target->at("tier").integer();
    expect_value(tier==1 || tier==2,"unexpected FV EG tier");
    const auto root=visible_terminal_board(view);
    expect_value(root.has_value(),"FV EG root is incomplete");
    const auto label=tactical::analyze(*root,rules,{limits.max_distance,limits.tactical_nodes});
    expect_value(proven_win(label,winner_sign(*root)) && level(*label.terminal_distance)==tier &&
                 *label.terminal_distance==target->at("distance").integer(),"FV EG root label drifted");
    const auto before=grade(*root,old,rules,tier,limits);
    expect_value(before==target->at("correct").integer(),"FV EG original judgment drifted");
    std::cout<<",\"tier\":"<<tier<<",\"before\":"<<before
             <<",\"after\":"<<grade(*root,next,rules,tier,limits);
  }
  if (mode=="effect") {
    expect_value(!(old==next),"FV effect point has no move change");
    std::cout<<",\"pairs\":[";
    const int repeats=spec.at("repeats").integer(), cap=spec.at("cap").integer();
    for (const auto continuation_policy:{t1,heuristic}) {
      for (int repeat=0;repeat<repeats;++repeat) {
        if (repeat || continuation_policy.heuristic_seats) std::cout<<',';
        const auto key=mix_seed(seed,mix_seed(state.ply,mix_seed(state.to_move,repeat)));
        std::cout<<'[';
        continuation(state,history,old,rules,prior,continuation_policy,key,cap);
        std::cout<<',';
        continuation(state,history,next,rules,prior,continuation_policy,key,cap);
        std::cout<<']';
      }
    }
    std::cout<<']';
  } else {
    std::cout<<",\"ns\":"<<trace.ns<<",\"nodes\":"<<proof.nodes<<",\"exhausted\":"<<proof.budget_exhausted
             <<",\"fired\":"<<fired<<",\"peak_bytes\":"<<proof.table_peak_bytes;
  }
  std::cout<<'}'<<'\n';
}

void play(uint64_t seed,const Rules& rules,const OpeningPrior& prior,const Json& spec) {
  Rng opening(seed), random(mix_seed(seed,1));
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  uint64_t layout=0;
  for (auto& seat:layouts) {
    generate_layout(seat,opening);
    for (int rank:seat) layout=mix_seed(layout,rank+1);
  }
  const auto first=rules.random_first_seat ? static_cast<int>(opening.below(kSeats)) : 0;
  State state;
  init_state(state,layouts,first,rules);
  DecisionHistory history(state,t1,rules);
  const auto mode=spec.at("mode").str();
  const auto& targets=spec.at("targets").array;
  size_t index=0;
  while (state.result==Result::Ongoing && (mode=="probe" || index<targets.size())) {
    const auto view=observe(state,state.to_move,full);
    const auto shadow=random;
    const auto old=select_move(view,rules,t1,history,prior,random);
    if (mode=="probe") evaluate(state,history,old,rules,prior,shadow,random.s,seed,spec,nullptr);
    if (index<targets.size() && targets[index].at("ply").integer()==state.ply)
      evaluate(state,history,old,rules,prior,shadow,random.s,seed,spec,&targets[index++]);
    apply_move(state,history,old,rules);
  }
  expect_value(index==targets.size(),"FV did not reach all target roots");
  std::cout<<"{\"type\":\"end\",\"plies\":"<<state.ply<<",\"layout\":\""<<layout
           <<"\",\"first\":"<<first<<",\"result\":"<<int(state.result)<<'}'<<'\n';
}

void fallback(const Observation& view,const Rules& rules,const OpeningMarks& marks) {
  auto scorer=DecisionScorer(view,rules,candidate,&marks,nullptr,nullptr,full);
  Rng rng(17), baseline_rng(17);
  TacticalProofTrace trace;
  scorer.proof_trace=&trace;
  Move before, after;
  expect_value(DecisionScorer(view,rules,t1,&marks).choose(baseline_rng,before) &&
               scorer.choose(rng,after) && before==after && rng.s==baseline_rng.s && trace.analysis.nodes==0,
               "FV ran without a reconstructible full board");
}

void controls(Rules rules) {
  eg_test::proof_controls(rules,{50000,250000,5});
  rules.eliminate_exhausted_movers=false;
  rules.check_involved_no_move=false;
  rules.marshal_reveals_flag=true;
  auto state=c5::empty_position();
  state.to_move=1;
  c5::put(state,0,0,c5::point(0,5,1),Flag);
  c5::put(state,0,1,c5::point(1,4,2),Regiment);
  c5::put(state,2,0,c5::point(2,5,1),Flag);
  c5::put(state,2,1,c5::point(2,4,2),Engineer);
  c5::put(state,1,0,c5::point(1,5,1),Flag);
  c5::put(state,1,1,c5::point(1,3,1),Marshal);
  c5::put(state,0,2,c5::point(1,4,1),Bomb);
  const Move contact{static_cast<uint8_t>(c5::point(1,3,1)),static_cast<uint8_t>(c5::point(1,4,1))};
  expect_value(is_legal(state,contact),"FV complete-dual contact is illegal");
  step(state,contact,rules);
  expect_value(state.result==Result::Ongoing && state.to_move==0 && state.flag_revealed[1],
               "FV complete-dual fixture failed to reach an ongoing root");
  const auto view=observe(state,0,full);
  const auto dual=observe(state,0,IdentityVisibility::AllyAndPublic);
  const auto dark=observe(state,0,IdentityVisibility::OwnAndPublic);
  const OpeningMarks marks(view,false);
  expect_value(same_observation(view,dual) && !provable_team_win(view,rules,&marks),
               "FV fixture lacks the dual/full observation overlap after the immediate check");
  int changed=0;
  for (unsigned seed=0;seed<64;++seed) {
    for (const auto visibility:{IdentityVisibility::OwnAndPublic,IdentityVisibility::AllyAndPublic,full}) {
      Rng old_rng(seed), new_rng(seed);
      Move old, next;
      // Pass the same complete observation even under the dark mode.
      auto scorer=DecisionScorer(view,rules,candidate,&marks,nullptr,nullptr,visibility);
      TacticalProofTrace trace;
      scorer.proof_trace=&trace;
      expect_value(DecisionScorer(view,rules,t1,&marks).choose(old_rng,old) && scorer.choose(new_rng,next),
                   "FV controls did not select a move");
      if (visibility==full) {
        expect_value(proven_win(trace.analysis,1) && trace.analysis.terminal_distance==2 &&
                     trace.analysis.move==next && trace.analysis.proof_nodes>0 && new_rng.s==seed,
                     "FV failed to use the independently checked two-ply win");
        changed+=!(old==next);
      } else expect_value(trace.analysis.nodes==0 && next==old && old_rng.s==new_rng.s,
                          "FV fired or changed selection outside full mode");
    }
  }
  expect_value(changed>0,"FV complete-observation fixture did not change T1 in full mode");
  // Even an explicit full-mode request cannot solve a view containing hidden ranks.
  fallback(dark,rules,marks);
  // An empty seat could await retirement under these rules.
  rules.flag_eliminates=false;
  fallback(view,rules,marks);
  std::cout<<"PASS complete dual/dark mode controls; full changed="<<changed<<"/64\n";
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==2 || argc==5,"usage: fv RULES [PRIOR SEED SPEC]");
    Rules rules;
    std::string error;
    if (!parse_rules(read_text(argv[1]),rules,error)) throw std::runtime_error(error);
    expect_value(!rules.ccw,"FV requires explicit clockwise rules");
    if (argc==2) controls(rules);
    else {
      const auto prior=load_opening_prior(argv[2]);
      const auto spec=parse_json(read_text(argv[4]));
      const auto mode=spec.at("mode").str();
      expect_value(prior && (mode=="probe" || mode=="eg" || mode=="effect"),"invalid FV arguments");
      play(std::stoull(argv[3]),rules,prior->weights,spec);
    }
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
