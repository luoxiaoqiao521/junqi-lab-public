#include "../../sim/branch.h"
#include "../../sim/visible_terminal.h"
#include "../../core/layout.h"
#include <cassert>
#include <iostream>

void continuation_fixtures() {
  using namespace jq;
  using branch::Game;
  for (uint64_t index=0; index<16; ++index) {
    const int first=static_cast<int>(index%kSeats);
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    Rng layout_rng(910211+index);
    for (auto& row:layouts) generate_layout(row,layout_rng);
    Game base, changed;
    std::string error;
    assert(parse_rules(read_text("config/ruleset-selfplay.json"),base.rules,error));
    changed.rules=base.rules;
    init_state(base.state,layouts,first,base.rules);
    const int viewer=next_seat(first,base.rules), hidden=(viewer+1+static_cast<int>(index%3))%kSeats;
    auto& row=layouts[hidden];
    const auto first_rank=std::find_if(std::begin(row),std::end(row),[](int rank){return rank>=Platoon;});
    assert(first_rank!=std::end(row));
    const auto other=std::find_if(first_rank+1,std::end(row),[&](int rank){return rank>=Platoon && rank!=*first_rank;});
    assert(other!=std::end(row));
    std::iter_swap(first_rank,other);
    assert(valid_layout(row));
    init_state(changed.state,layouts,first,changed.rules);
    assert(state_hash(base.state)!=state_hash(changed.state));
    const branch::Continuation continuation{"flag-route-belief",simulation_policy("flag-route-belief"),nullptr,team_of(viewer)};
    base.continuation_history=decision_history(base.state,continuation.policy,base.rules);
    changed.continuation_history=decision_history(changed.state,continuation.policy,changed.rules);
    std::vector<Move> legal;
    legal_moves(base.state,legal);
    const auto quiet=std::find_if(legal.begin(),legal.end(),[&](Move move) {
      return base.state.seat_at[move.to]==kNone && is_legal(changed.state,move);
    });
    assert(quiet!=legal.end());
    assert(same_observation(observe(base.state,kNone),observe(changed.state,kNone)));
    const auto before=branch::play(base,*quiet), after=branch::play(changed,*quiet);
    assert(before.outcome==Outcome::Move && after.outcome==Outcome::Move);
    assert(base.state.to_move==viewer && changed.state.to_move==viewer);
    assert(same_observation(observe(base.state,viewer),observe(changed.state,viewer)));
    assert(base.continuation_history->marks().ranks==changed.continuation_history->marks().ranks);
    Rng left(450211+index),right=left;
    assert(branch::choose(base,nullptr,left,nullptr,&continuation)==
           branch::choose(changed,nullptr,right,nullptr,&continuation));
    assert(left.s==right.s);
  }
  using R=Result;
  std::ostringstream improves, wins, both, truncated;
  branch::pair_flags(improves,R::Team1Wins,R::Draw,{R::Team1Wins,R::Team1Wins},0);
  branch::pair_flags(wins,R::Draw,R::Team0Wins,{R::Draw,R::Team0Wins},0);
  branch::pair_flags(both,R::Draw,R::Team1Wins,{R::Draw,R::Team0Wins},1);
  branch::pair_flags(truncated,R::Truncated,R::Team0Wins,{R::Team1Wins,R::Draw},0);
  assert(improves.str()=="\"move_improves_only_with_continuation\"");
  assert(wins.str()=="\"wins_only_with_continuation\"");
  assert(both.str()=="\"move_improves_only_with_continuation\",\"wins_only_with_continuation\"");
  assert(truncated.str().empty());
}

void elimination_fixture() {
  using namespace jq;
  branch::Game game;
  std::string error;
  assert(parse_rules(read_text("config/ruleset-selfplay.json"),game.rules,error));
  game.rules.truncation_cap=4;
  game.name="random";
  Observation view{};
  std::fill_n(view.seats,kNodes,int8_t(kNone));
  const auto put=[&](int point,int seat,Rank rank) {
    view.seats[point]=static_cast<int8_t>(seat);
    view.ranks[point]=static_cast<int8_t>(rank);
  };
  put(26,0,Flag); put(51,0,Bomb);
  put(56,1,Flag); put(21,1,Company);
  put(86,2,Flag); put(81,2,Company);
  put(116,3,Flag); put(96,3,Company);
  game.state=visible_terminal_board(view).value();
  auto forced=game;
  const Move root{51,56};
  assert(is_legal(game.state,root));
  const auto event=branch::play(forced,root);
  assert(event.eliminated_mask&(1<<1));
  assert(forced.state.result==Result::Ongoing);
  const branch::Continuation mode{"heuristic-all",simulation_policy("heuristic-all"),nullptr,0};
  std::ostringstream summary;
  branch::continue_game(summary,game,root,Rng(42),nullptr,false,&mode,true);
  const auto report=parse_json(summary.str());
  bool saw_partner=false;
  for (const auto& frame:report.at("frames").array) {
    const int seat=frame.array[1].integer();
    assert(seat!=1);
    assert(frame.array[2].str()==(seat%2==0 ? "heuristic-all" : "random"));
    saw_partner=saw_partner || seat==2;
  }
  assert(saw_partner);
}

int main(int argc,char** argv) {
  using namespace jq;
  if (argc==2 && std::string_view(argv[1])=="--continuation") {
    continuation_fixtures();
    elimination_fixture();
    std::cout<<"PASS continuation isolation 16/16, elimination and 4 outcome classifications\n";
    return 0;
  }
  branch::Game game;
  std::string error;
  expect_value(parse_rules(read_text("config/ruleset-selfplay.json"),game.rules,error),"invalid rules");
  Observation view{};
  std::fill_n(view.seats,kNodes,int8_t(kNone));
  const auto put=[&](int point,int seat,Rank rank) {
    view.seats[point]=static_cast<int8_t>(seat);
    view.ranks[point]=static_cast<int8_t>(rank);
  };
  put(26,0,Flag);
  put(51,0,Bomb);
  put(56,1,Flag);
  put(21,1,Company);
  put(116,3,Flag);
  put(96,3,Company);
  const Move quiet{51,50}, reply{21,26};
  game.state=visible_terminal_board(view).value();
  assert(is_legal(game.state,quiet));
  branch::play(game,quiet);
  assert(game.state.result==Result::Ongoing && game.state.no_progress==1);
  assert(is_legal(game.state,reply));
  branch::play(game,reply);
  assert(game.state.result==Result::Team1Wins);
  view.ply=128;
  view.quiet_clock=69;
  game.state=visible_terminal_board(view).value();
  assert(game.state.ply==128 && game.state.no_progress==69);
  std::ostringstream summary;
  branch::continue_game(summary,game,quiet,Rng(42),nullptr,false);
  const auto result=parse_json(summary.str());
  assert(result.at("result").integer()==int(Result::Draw) && result.at("plies").integer()==1);
  assert(result.at("end_reason").str()=="no_progress_draw" && result.at("first_opponent_reply").type=='n');
  const Move alternative{51,56};
  assert(is_legal(game.state,alternative));
  std::ostringstream alternative_summary;
  branch::continue_game(alternative_summary,game,alternative,Rng(42),nullptr,false);
  const auto alternative_result=parse_json(alternative_summary.str());
  assert(alternative_result.at("result").integer()==int(Result::Team1Wins));
  assert(alternative_result.at("piece_delta").array[0].integer()<0);
}
