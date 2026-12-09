#include "../../sim/branch.h"
#include "../../sim/visible_terminal.h"
#include <cassert>

int main() {
  using namespace jq;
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
