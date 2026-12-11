#pragma once
#include "../core/json.h"
#include "../core/moves.h"
#include "../observe/observation.h"
#include <optional>
#include <tuple>

namespace jq::intruder_guard {

inline bool enabled(const Json& observation_config) {
  const auto flag=observation_config.object.find("intruder_bomb");
  return flag!=observation_config.object.end() && flag->second.boolean();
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

}  // namespace jq::intruder_guard
