#pragma once
#include "../core/moves.h"
#include "../core/rules.h"
#include "../observe/observation.h"
#include <array>
#include <bitset>
#include <queue>

namespace jq::review_geometry {
constexpr int unreachable = kNodes + 1;
using FlagDistances = std::array<int,kSeats>;

inline bool known_capture(const Observation& view, Move move, const Rules& rules) {
  const int target = view.rank_at(move.to);
  if (target == Unknown || view.rank_at(move.from) == Unknown) return false;
  const auto result = resolve(view.rank_at(move.from),target,rules);
  return result == Outcome::AttackerWins || result == Outcome::BothRemoved;
}

struct FlagRouteBoard {
  const Observation& view;
  int rank;
  int flag;
  int seat_at(int n) const { return n == flag ? 1 : view.seat_at(n) < 0 ? kNone : 0; }
  int rank_at(int) const { return rank; }
  int team(int seat) const { return seat; }
};

// Frozen blockers. Intermediate steps must be quiet; only the target flag can be captured.
// An occupied origin is allowed as a starting point, never as a transit point.
inline int route_to_flag(const Observation& view, int flag, int rank, const std::vector<int>& sources) {
  const FlagRouteBoard route{view,rank,flag};
  std::array<std::vector<int>,kNodes> reverse;
  std::vector<Move> moves;
  for (int node=0;node<kNodes;++node) {
    if (view.seat_at(node)>=0) continue;
    moves.clear();
    gen_piece_moves(route,0,node,moves);
    for (auto move : moves) reverse[move.to].push_back(node);
  }
  std::array<int,kNodes> distance;
  distance.fill(unreachable);
  std::queue<int> queue;
  queue.push(flag);
  distance[flag]=0;
  while (!queue.empty()) {
    const int to=queue.front();
    queue.pop();
    for (int from : reverse[to]) if (distance[from]==unreachable) {
      distance[from]=distance[to]+1;
      queue.push(from);
    }
  }
  int best=unreachable;
  for (int source : sources) {
    moves.clear();
    gen_piece_moves(route,0,source,moves);
    for (auto move : moves) best=std::min(best,1+distance[move.to]);
  }
  return best;
}

template<class IsFlag>
std::array<int,kNodes> flag_routes(const Observation& view,const Rules& rules,IsFlag is_flag) {
  std::array<int,kNodes> distances;
  distances.fill(unreachable);
  std::array<std::vector<int>,2> movers;
  const int team=view.team(view.viewer);
  for (int node=0;node<kNodes;++node) {
    const int owner=view.seat_at(node), rank=view.rank_at(node);
    if (owner>=0 && view.team(owner)==team && rank!=Unknown &&
        can_leave_node(rank,node) && resolve(rank,Flag,rules)!=Outcome::DefenderWins) {
      movers[rank==Engineer ? 0 : 1].push_back(node);
    }
  }
  const int representatives[]{Engineer,Platoon};
  for (int node=0;node<kNodes;++node) {
    const int owner=view.seat_at(node);
    if (owner<0 || view.team(owner)==team || !is_flag(node)) continue;
    for (size_t group=0;group<movers.size();++group) {
      if (movers[group].empty()) continue;
      distances[node]=std::min(distances[node],route_to_flag(view,node,representatives[group],movers[group]));
    }
  }
  return distances;
}

inline FlagDistances flag_distances(const Observation& view,const Rules& rules) {
  const auto paths=flag_routes(view,rules,[&](int n){return view.rank_at(n)==Flag;});
  FlagDistances distances;
  distances.fill(unreachable);
  for (int n=0;n<kNodes;++n) if (paths[n]<unreachable)
    distances[view.seat_at(n)]=std::min(distances[view.seat_at(n)],paths[n]);
  return distances;
}

inline void keep_captured_flags(const Observation& before,const Observation& after,FlagDistances& distance) {
  for (int n=0;n<kNodes;++n) {
    const int owner=before.seat_at(n);
    if (before.rank_at(n)==Flag && before.team(owner)!=before.team(before.viewer) &&
        (after.seat_at(n)!=owner || after.rank_at(n)!=Flag)) distance[owner]=0;
  }
}

struct Threats {
  std::bitset<kNodes> enemy_targets;
  std::bitset<kNodes> friendly_flags;
};

inline Threats threats(const Observation& view,const Rules& rules) {
  Threats out;
  const int team=view.team(view.viewer);
  std::vector<Move> moves;
  for (int seat=0;seat<kSeats;++seat) {
    gen_moves(view,seat,moves);
    for (auto move : moves) {
      if (view.seat_at(move.to)<0 || !known_capture(view,move,rules)) continue;
      if (view.team(seat)==team) out.enemy_targets.set(move.to);
      else if (view.rank_at(move.to)==Flag) out.friendly_flags.set(move.to);
    }
  }
  return out;
}

inline bool opens_rail(const Observation& before,const Observation& after,Move move) {
  const auto& board=Board::get();
  bool vacated=false;
  for (int node=0;node<kNodes;++node)
    if (board.node(node).rail && before.seat_at(node)>=0 && after.seat_at(node)<0) vacated=true;
  if (!vacated) return false;
  std::vector<Move> previous, current;
  for (int node=0;node<kNodes;++node) {
    const int owner=before.seat_at(node), rank=before.rank_at(node);
    if (node==move.from || owner<0 || before.team(owner)!=before.team(before.viewer) ||
        after.seat_at(node)!=owner || rank==Unknown || !board.node(node).rail) continue;
    previous.clear();
    current.clear();
    gen_piece_moves(before,owner,node,previous);
    gen_piece_moves(after,owner,node,current);
    const auto& road=board.road(node);
    for (auto candidate : current) {
      if (board.node(candidate.to).rail && std::find(road.begin(),road.end(),candidate.to)==road.end() &&
          std::find(previous.begin(),previous.end(),candidate)==previous.end()) return true;
    }
  }
  return false;
}
}
