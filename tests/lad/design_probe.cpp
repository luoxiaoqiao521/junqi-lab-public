#include "../../sim/visible_terminal.h"
#include <fstream>
#include <iostream>
#include <stdexcept>

namespace {
using namespace jq;

void require(bool condition, const char* message) {
  if (!condition) throw std::runtime_error(message);
}

Observation position(int turn) {
  Observation root{};
  root.viewer=root.turn=turn;
  std::fill_n(root.seats,kNodes,int8_t(kNone));
  std::fill_n(root.ranks,kNodes,Unknown);
  for (int seat=0;seat<kSeats;++seat) {
    const int flag=Board::get().seat_node(seat,5,1);
    root.seats[flag]=static_cast<int8_t>(seat);
    root.ranks[flag]=Flag;
  }
  return root;
}

void put(Observation& root,int node,int seat,Rank rank) {
  root.seats[node]=static_cast<int8_t>(seat);
  root.ranks[node]=rank;
}

StepInfo play(State& state,Move move,const Rules& rules) {
  require(is_legal(state,move),"probe move is illegal");
  return step(state,move,rules);
}

void last_enemy_mover(const Rules& rules) {
  auto root=position(2);
  put(root,110,0,Marshal);
  put(root,61,1,Platoon);
  put(root,60,2,Corps);
  put(root,112,3,Platoon);
  auto state=visible_terminal_board(root).value();
  play(state,{60,61},rules);
  play(state,{112,111},rules);
  require(state.to_move==0 && std::none_of(std::begin(state.out),std::end(state.out),[](bool out){return out;}),
          "probe root must have all four seats and turn 0");
  std::vector<Move> moves;
  legal_moves(state,moves);
  const auto wins=std::count_if(moves.begin(),moves.end(),[&](Move move){
    return visible_result(state,move,rules)==Result::Team0Wins;
  });
  const auto capture=play(state,{110,111},rules);
  require(capture.outcome==Outcome::AttackerWins && state.result==Result::Ongoing &&
          state.to_move==2 && capture.eliminated_mask==(1u<<1) && !state.out[3] && wins==0,
          "expected no one-ply win after last enemy mover capture");
  gen_moves(StateView{state},3,moves);
  require(moves.empty(),"seat 3 must have no legal reply");
  play(state,{61,60},rules);
  require(state.result==Result::Team0Wins,"expected the following allied move to win");
  std::cout<<"PASS last enemy mover 110->111: 0 team-winning moves; ongoing with ally to play; ally 61->60 then wins\n";
}

void last_enemy_flag(const Rules& rules) {
  auto root=position(0);
  put(root,51,0,Marshal);
  put(root,35,1,Platoon);
  put(root,111,2,Corps);
  put(root,110,3,Platoon);
  auto state=visible_terminal_board(root).value();
  const auto first=play(state,{51,56},rules);
  require(first.eliminated_mask==(1u<<1) && state.result==Result::Ongoing && state.to_move==2,
          "expected first enemy flag to leave the match ongoing");
  const auto last=play(state,{111,116},rules);
  require(last.eliminated_mask==(1u<<3) && state.result==Result::Team0Wins,
          "expected last enemy flag to win");
  std::cout<<"PASS first flag 51->56: ongoing; last flag 111->116: team win from a three-occupied-seat root\n";
}
}

int main(int argc,char** argv) {
  if (argc!=2) return 2;
  try {
    jq::Rules rules;
    std::ifstream config(argv[1]);
    const std::string text{std::istreambuf_iterator<char>(config),std::istreambuf_iterator<char>()};
    std::string error;
    if (!jq::parse_rules(text,rules,error)) throw std::runtime_error(error);
    last_enemy_mover(rules);
    last_enemy_flag(rules);
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
