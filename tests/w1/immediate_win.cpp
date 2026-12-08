#include "../../sim/archive_review.h"
#include "../../sim/decision.h"
#include "judgment.h"
#include <iostream>

namespace {
using namespace jq;
using Position = Observation;

Position empty_position() {
  Position position;
  position.ply=120;
  std::fill_n(position.seats,kNodes,int8_t(kNone));
  std::fill_n(position.ranks,kNodes,Unknown);
  return position;
}

void put(Position& position,int node,int8_t seat,Rank rank) {
  position.seats[node]=seat;
  position.ranks[node]=rank;
}

State truth(const Position& position) { return visible_terminal_board(position).value(); }

Result after(const Position& position,Move move,const Rules& rules) {
  auto state=truth(position);
  expect_value(is_legal(state,move),"fixture move is illegal");
  step(state,move,rules);
  return state.result;
}

bool picks(const DecisionScorer& player,Move expected,uint64_t seed=42) {
  Rng rng(seed);
  Move action;
  return player.choose(rng,action) && action==expected;
}

void corps_endgame(const Rules& rules) {
  auto position=empty_position();
  put(position,0,0,Bomb);
  put(position,9,0,Platoon);
  put(position,2,1,Corps);
  put(position,56,1,Flag);
  const Move attack{0,2};
  std::vector<Move> legal;
  legal_moves(truth(position),legal);
  const DecisionScorer player(position,rules,DecisionKind::FlagRoute);
  expect_value(legal.size()==38 && std::count_if(legal.begin(),legal.end(),[&](Move move){
    return after(position,move,rules)==Result::Team0Wins;
  })==1 && after(position,attack,rules)==Result::Team0Wins,"unique winning move in 38 legal moves");
  expect_value(player.score(attack).total()==4 && std::any_of(legal.begin(),legal.end(),[&](Move move){
    return player.score(move).total()==6;
  }),"ordinary scores must still favor a non-winning move");
  expect_value(picks(player,attack),"full information win takes priority");
  const auto dark=observe(truth(position),0);
  expect_value(picks(DecisionScorer(dark,rules,DecisionKind::FlagRoute),attack),"dark win without history");
  OpeningMarks marks(dark,false);
  marks.ranks[2]=(1u<<Corps)|(1u<<Marshal);
  marks.ranks[56]=1u<<Flag;
  auto search_player=DecisionScorer(dark,rules,DecisionKind::FlagRouteEvidence,&marks);
  const SearchPlayerConfig config{};
  search_player.search.config=&config;
  expect_value(picks(search_player,attack),"dark win bypasses search");
  auto variant=position;
  auto isolation_marks=marks;
  isolation_marks.ranks[2]=all_evidence_ranks&~((1u<<Flag)|(1u<<Mine));
  for (uint64_t seed=0;seed<16;++seed) {
    auto original=position;
    put(original,2,1,static_cast<Rank>(Bomb+seed/8));
    put(variant,2,1,static_cast<Rank>(Platoon+seed%8));
    const auto a=observe(truth(original),0), b=observe(truth(variant),0);
    expect_value(state_hash(truth(original))!=state_hash(truth(variant)) && same_observation(a,b) &&
                 after(original,attack,rules)==Result::Team0Wins && after(variant,attack,rules)==Result::Team0Wins,
                 "hidden-rank substitutions preserve a genuine win and the observation");
    const DecisionScorer first(a,rules,DecisionKind::FlagRouteEvidence,&isolation_marks);
    const DecisionScorer second(b,rules,DecisionKind::FlagRouteEvidence,&isolation_marks);
    expect_value(picks(first,attack,seed) && picks(second,attack,seed),"hidden-rank isolation");
  }
  put(position,0,0,Corps);
  expect_value(!provable_team_win(observe(truth(position),0),rules,&marks),"target can defeat attacker");
  put(position,0,0,Bomb);
  put(position,52,1,Mine);
  marks.ranks[52]=(1u<<Mine)|(1u<<Platoon);
  expect_value(!provable_team_win(observe(truth(position),0),rules,&marks),"remaining enemy mobility ambiguous");
  put(position,52,kNone,Unknown);
  put(position,9,kNone,Unknown);
  expect_value(after(position,attack,rules)==Result::Truncated &&
               !provable_team_win(observe(truth(position),0),rules,&marks),"simultaneous exhaustion");
}

void flag_and_mine(const Rules& rules) {
  auto position=empty_position();
  put(position,51,0,Bomb);
  put(position,4,0,Platoon);
  put(position,56,1,Flag);
  put(position,58,1,Mine);
  put(position,30,1,Corps);
  const Move attack{51,56};
  const auto dark=observe(truth(position),0);
  OpeningMarks marks(dark,false);
  marks.ranks[56]=marks.ranks[58]=(1u<<Flag)|(1u<<Mine);
  marks.ranks[30]=1u<<Corps;
  auto swapped=position;
  put(swapped,56,1,Mine);
  put(swapped,58,1,Flag);
  expect_value(same_observation(dark,observe(truth(swapped),0)),"flag and mine same observation");
  expect_value(after(position,attack,rules)==Result::Team0Wins && after(swapped,attack,rules)==Result::Ongoing &&
               !provable_team_win(dark,rules,&marks),"flag and mine split verdict");
  put(position,30,kNone,Unknown);
  put(swapped,30,kNone,Unknown);
  auto different_outcomes=rules;
  different_outcomes.bomb_captures_flag=true;
  expect_value(resolve(Bomb,Flag,different_outcomes)!=resolve(Bomb,Mine,different_outcomes) &&
               after(position,attack,different_outcomes)==Result::Team0Wins &&
               after(swapped,attack,different_outcomes)==Result::Team0Wins &&
               provable_team_win(observe(truth(position),0),different_outcomes,&marks)==attack,
               "flag and mine both win with different collision outcomes");
}

void ally_mobility(const Rules& rules) {
  auto position=empty_position();
  put(position,51,0,Bomb);
  put(position,4,0,Platoon);
  put(position,56,1,Flag);
  put(position,82,2,Mine);
  put(position,86,2,Flag);
  put(position,116,3,Flag);
  const Move attack{51,56};
  const auto dark=observe(truth(position),0);
  OpeningMarks marks(dark,false);
  for (const int node:{56,86,116}) marks.ranks[node]=1u<<Flag;
  marks.ranks[82]=(1u<<Mine)|(1u<<Platoon);
  auto mobile=position;
  put(mobile,82,2,Platoon);
  expect_value(same_observation(dark,observe(truth(mobile),0)),"ally substitutions preserve observation");
  expect_value(after(position,attack,rules)==(rules.eliminate_exhausted_movers?Result::Ongoing:Result::Team0Wins) &&
               after(mobile,attack,rules)==Result::Ongoing && !provable_team_win(dark,rules,&marks),
               "ambiguous allied mobility across profiles");
  if (rules.eliminate_exhausted_movers) put(position,116,kNone,Unknown);
  marks.ranks[82]=1u<<Mine;
  const auto proven=provable_team_win(observe(truth(position),0),rules,&marks);
  expect_value(after(position,attack,rules)==Result::Team0Wins && proven &&
               after(position,*proven,rules)==Result::Team0Wins,"fixed allied mobility wins");
}
}

int main(int argc,char** argv) {
  if (argc==9) return w1::judgment_main(argc,argv);
  if (argc!=3) return 2;
  try {
    jq::Rules training,legacy,archive;
    std::string error;
    const auto config=jq::read_text(argv[2]);
    jq::expect_value(jq::parse_rules(jq::read_text(argv[1]),training,error) &&
                     jq::parse_rules(config,legacy,error) &&
                     jq::parse_rules(jq::archive_review_rules(config,true),archive,error),"fixture rules");
    corps_endgame(training);
    flag_and_mine(training);
    for (const auto& rules:{training,legacy,archive}) ally_mobility(rules);
    std::cout << "PASS 38-move full and dark wins, rejection cases, flag/mine, allied mobility (3 profiles), isolation 16/16\n";
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
