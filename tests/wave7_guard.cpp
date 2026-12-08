#include "../sim/arena_protocol.h"
#include "../sim/public_policy_value_input.h"
#include "../sim/public_flag_reply.h"
#include "m1_sample_io.h"

namespace {
using namespace m1;

#include "wave7_public_guard.h"

// Referee-only diagnostic after committing the choice. Never used by select().
bool true_reply(const State& state,int actor,const Rules& rules) {
  if (state.result!=Result::Ongoing || team_of(state.to_move)==team_of(actor)) return false;
  const auto view=observe(state,state.to_move);
  std::vector<Move> legal;
  gen_moves(view,state.to_move,legal);
  for (auto move:legal) if (state.rank_at[move.to]==Flag && state.seat_at[move.to]>=0 &&
      team_of(state.seat_at[move.to])==team_of(actor) && resolve(state.rank_at[move.from],Flag,rules)!=Outcome::DefenderWins) return true;
  return false;
}

void play(State state,const Tower& model,const Rules& rules,int team,bool guarded,int opponent,unsigned seed) {
  std::array<Prefix,kSeats> hist{Prefix(observe(state,0)),Prefix(observe(state,1)),Prefix(observe(state,2)),Prefix(observe(state,3))};
  std::array<Rng,kSeats> streams{Rng(mix_seed(seed,0)),Rng(mix_seed(seed,1)),Rng(mix_seed(seed,2)),Rng(mix_seed(seed,3))};
  Counts own,other;
  while (state.result==Result::Ongoing) {
    const int s=state.to_move;
    const auto view=observe(state,s);
    const bool focus=team_of(s)==team;
    Move move{};
    if (focus || opponent==0) move=select(model,view,hist[s],rules,focus && guarded,focus?own:other);
    else expect_value(DecisionScorer(view,rules,opponent==1?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic)
                      .choose(streams[s],move),"empty legacy choice");
    const auto old=state;
    const auto ev=step(state,move,rules);
    if (focus) own.actual+=true_reply(state,s,rules);
    for (int j=0;j<kSeats;++j) hist[j].advance(observe(old,j),observe(state,j),arena_public_event(state.ply,ev),rules);
  }
  const int score=state.result==Result::Draw?1:(state.result==Result::Truncated?-1:2*int(int(state.result)==team+1));
  std::cout<<team<<' '<<guarded<<' '<<opponent<<' '<<score<<' '<<state.ply<<' '<<own.decisions<<' '<<own.risk<<' '
           <<own.unresolved<<' '<<own.changed<<' '<<own.actual<<' '<<own.clears<<' '<<own.would_risk<<'\n';
}

Rules rules_file(const char* path) {
  Rules rules; std::string error;
  expect_value(parse_rules(read_text(path),rules,error),"invalid native rule profile"); return rules;
}

int run(int argc,char** args) {
  expect_value(argc==6,"expected dark-rules active-rules weights opening family");
  const auto dark=rules_file(args[1]), active=rules_file(args[2]);
  auto normalized=active;
  normalized.marshal_reveals_flag=false;
  expect_value(rules_hash(normalized)==rules_hash(dark),"unverified rule delta");
  Model model;
  model_io(model,args[3],rules_hash(dark),false);
  std::ifstream file(args[4]);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  for (auto& row:layouts) {
    for (auto& slot:row) { int rank; expect_value(bool(file>>rank) && rank>=Flag && rank<RankCount,"invalid rank"); slot=int8_t(rank); }
    expect_value(valid_layout(row),"invalid opening");
  }
  expect_value((file>>std::ws).eof(),"opening tail");
  const int family=std::stoi(args[5]);
  State start;
  init_state(start,layouts,family%4,active);
  for (int opp=0;opp<3;++opp) for (int team=0;team<2;++team) for (bool guard:{false,true})
    play(start,model.policy,active,team,guard,opp,915601+family);
  return 0;
}
}

int main(int argc,char** args) {
  try { return run(argc,args); }
  catch (const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
}
