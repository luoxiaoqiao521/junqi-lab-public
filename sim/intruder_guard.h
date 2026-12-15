#pragma once
#include "../core/json.h"
#include "../core/moves.h"
#include "../observe/observation.h"
#include <optional>
#include <tuple>
#include <utility>
namespace jq::intruder_guard {
enum class Mode { Off, Broad, First };

inline Mode mode(const Json& observation_config) {
  const auto flag=observation_config.object.find("intruder_bomb");
  if (flag==observation_config.object.end()) return Mode::Off;
  if (flag->second.type=='s' && flag->second.text=="first") return Mode::First;
  return flag->second.boolean() ? Mode::Broad : Mode::Off;
}

inline bool enabled(const Json& observation_config) { return mode(observation_config)!=Mode::Off; }

// Keep one pending arrival until its first response is considered.
struct Arrival {
  int target=-1, owner=-1, ply=-1;
  int reply(const Observation& view) {
    if (target<0) return -1;
    if (view.ply<=ply+2 && view.team(view.turn)!=view.team(Board::get().node(target).seat)) return -1;
    const int node=std::exchange(target,-1);
    return view.seat_at(node)==owner && view.team(view.turn)==view.team(Board::get().node(node).seat) ? node : -1;
  }
  void observe(int actor,int node,const Observation& view) {
    if (target>=0) return;
    const auto& square=Board::get().node(node);
    if (square.seat>=0 && view.team(square.seat)!=view.team(actor) && square.r>=4 &&
        view.seat_at(node)==actor && view.rank_at(node)>=Division)
      *this={node,actor,view.ply};
  }
};

inline std::optional<Move> first_bomb(const Observation& view,int target) {
  if (target<0) return {};
  std::vector<Move> legal;
  gen_moves(view,view.turn,legal);
  std::optional<Move> bomb;
  for (auto move:legal)
    if (move.to==target && view.rank_at(move.from)==Bomb) bomb=move;
  return bomb;
}

inline std::optional<Move> pick(const Observation& view) {
  const auto& board=Board::get();
  const int actor=view.turn, team=view.team(actor);
  std::vector<Move> moves;
  for (int from=0;from<kNodes;++from)
    if (view.seat_at(from)==actor && view.rank_at(from)==Bomb)
      gen_piece_moves(view,actor,from,moves);
  std::optional<Move> best;
  const auto key=[&](Move move) { return std::tuple{-view.rank_at(move.to),move.from,move.to}; };
  for (const auto move:moves) {
    const auto& node=board.node(move.to);
    const int owner=view.seat_at(move.to);
    if (node.seat>=0 && view.team(node.seat)==team && node.r>=4 &&
        owner>=0 && view.team(owner)!=team && view.rank_at(move.to)>=Division &&
        (!best || key(move)<key(*best))) best=move;
  }
  return best;
}

inline Move select(const Observation& view,bool guard,Move chosen,std::optional<Move> proven) {
  if (proven) return *proven;
  return guard ? pick(view).value_or(chosen) : chosen;
}

struct Guard {
  Mode mode;
  Arrival arrival{};
  bool first() const { return mode==Mode::First; }
  explicit operator bool() const { return mode!=Mode::Off; }
  Move select(const Observation& view,Move chosen,std::optional<Move> proven) {
    if (!first()) return intruder_guard::select(view,mode==Mode::Broad,chosen,proven);
    const int target=arrival.reply(view);
    return proven ? *proven : first_bomb(view,target).value_or(chosen);
  }
};
}  // namespace jq::intruder_guard
