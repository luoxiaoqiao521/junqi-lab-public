#pragma once
#include "../../sim/intruder_guard.h"
#include "../../sim/review_geometry.h"
#include "../../sim/visible_terminal.h"
#include <string_view>
#include <utility>

namespace jq {
std::optional<Move> full_proof_move(const State&,const Rules&);
}

namespace ev {
using namespace jq;

// IB's pending arrival and the last legal bomb in move generation order.
struct Arrival {
  int target=-1, owner=-1, ply=-1;

  int reply(const Observation& view) {
    if (target<0) return -1;
    if (view.ply<=ply+2 && view.team(view.turn)!=view.team(Board::get().node(target).seat)) return -1;
    const int node=std::exchange(target,-1);
    return view.seat_at(node)==owner && view.team(view.turn)==view.team(Board::get().node(node).seat) ? node : -1;
  }

  void observe(const StepInfo& event,const Observation& view) {
    if (target>=0) return;
    const int node=event.move.to;
    const auto& square=Board::get().node(node);
    if (square.seat>=0 && view.team(square.seat)!=view.team(event.seat) && square.r>=4 &&
        view.seat_at(node)==event.seat && view.rank_at(node)>=Division)
      *this={node,event.seat,view.ply};
  }
};

struct Decision {
  const Observation& view;
  const Rules& rules;
  std::optional<Move> first_bomb;
};

using Override=std::optional<Move>(*)(const Decision&);

inline bool is_intruder(const Observation& view,int target) {
  const auto& square=Board::get().node(target);
  const int owner=view.seat_at(target), team=view.team(view.turn);
  return square.seat>=0 && view.team(square.seat)==team && square.r>=4 &&
         owner>=0 && view.team(owner)!=team && view.rank_at(target)>=Division;
}

// Identical to the flag-distance field of the IB formal collector.
inline int flag_distance(const Observation& view,int target) {
  const int area=Board::get().node(target).seat;
  for (int node=0;node<kNodes;++node) {
    if (view.seat_at(node)!=area || view.rank_at(node)!=Flag) continue;
    return review_geometry::route_to_flag(view,node,view.rank_at(target),{target});
  }
  return -1;
}

inline constexpr std::pair<std::string_view,Override> registry[]={
  {"proof_full",[](const Decision& d) {
    const auto board=visible_terminal_board(d.view);
    return board ? full_proof_move(*board,d.rules) : std::optional<Move>{};
  }},
  {"intruder_bomb",[](const Decision& d) { return intruder_guard::pick(d.view); }},
  {"intruder_bomb_first",[](const Decision& d) { return d.first_bomb; }},
  {"intruder_bomb_first_or_near",[](const Decision& d) {
    if (d.first_bomb) return d.first_bomb;
    const auto move=intruder_guard::pick(d.view);
    if (!move) return move;
    const int distance=flag_distance(d.view,move->to);
    return distance>=0 && distance<=2 ? move : std::optional<Move>{};
  }},
};

using Arm=std::vector<Override>;

inline std::optional<Move> select(const Arm& arm,const Decision& d) {
  for (auto rule:arm)
    if (const auto move=rule(d)) return move;
  return {};
}

inline std::optional<Move> first_bomb(const Observation& view,int target) {
  if (target<0) return {};
  std::vector<Move> legal;
  gen_moves(view,view.turn,legal);
  std::optional<Move> bomb;
  for (auto move:legal)
    if (move.to==target && view.rank_at(move.from)==Bomb) bomb=move;
  return bomb;
}
}
