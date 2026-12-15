#pragma once
#include "../../sim/archive_review.h"
#include <bitset>

namespace rv2 {
using namespace jq;

enum Type { Road, RailOne, RegularLong, RegularArc, RegularCenter, Turn, EngineerArc, EngineerCenter,
            EnterCamp, LeaveCamp, EnterHQ, Contact, EnterTeam, EnterEnemy,
            RoadContact, RailContact, LongArc, Count };
using Tags=std::bitset<Count>;

inline bool arc(int from,int to) {
  const auto& b=Board::get();
  const auto a=b.node(from).seat, d=b.node(to).seat;
  return a!=kNone && d!=kNone && a!=d;
}

// Only classify moves returned by the core. Geometry is not inferred from the screen angle.
struct Route {
  int length=0;
  bool via_arc=false, via_center=false, turns=false;
  void edge(int a,int b,int origin) {
    ++length;
    via_arc|=arc(a,b);
    via_center|=a!=origin && Board::get().node(a).kind==NodeKind::Center;
  }
};

// A record gives endpoints only. Prefer an unobstructed Board::line, otherwise use
// a shortest open engineer path, breaking ties in the core's rail adjacency order.
inline Route straight(const State& state,Move move) {
  const auto& board=Board::get();
  for (const auto a:board.rail_refs(move.from)) for (const auto b:board.rail_refs(move.to)) {
    if (a.line!=b.line) continue;
    const auto& line=board.line(a.line);
    const int dir=a.index<b.index?1:-1;
    Route route;
    for (int i=a.index;i!=b.index;i+=dir) {
      const int next=line[i+dir];
      if (next!=move.to && state.seat_at[next]!=kNone) break;
      route.edge(line[i],next,move.from);
      if (next==move.to) return route;
    }
  }
  return {};
}

struct EngineerPaths {
  int origin=kNone;
  std::array<int,kNodes> parent{};
  void build(const State& state,int from) {
    origin=from;
    parent.fill(kNone);
    parent[from]=from;
    int queue[kNodes]={from}, tail=1;
    for (int head=0;head<tail;++head) {
      const int cur=queue[head];
      for (int next:Board::get().rail_adj(cur)) if (parent[next]==kNone) {
        parent[next]=cur;
        if (state.seat_at[next]==kNone) queue[tail++]=next;
      }
    }
  }
  Route detour(const State& state,Move move) {
    if (origin!=move.from) build(state,move.from);
    expect_value(parent[move.to]!=kNone,"missing engineer route");
    Route route;
    route.turns=true;
    for (int n=move.to;n!=origin;n=parent[n]) route.edge(parent[n],n,origin);
    return route;
  }
};

inline Tags classify(const State& state,Move move,EngineerPaths& paths) {
  const auto& board=Board::get();
  const auto& from=board.node(move.from);
  const auto& to=board.node(move.to);
  const bool engineer=state.rank_at[move.from]==Engineer;
  Route route=straight(state,move);
  if (!route.length) {
    const auto& roads=board.road(move.from);
    if (std::find(roads.begin(),roads.end(),move.to)==roads.end()) {
      expect_value(engineer,"missing ordinary route");
      route=paths.detour(state,move);
    }
  }
  Tags tags;
  tags[Road]=!route.length;
  tags[RailOne]=route.length==1;
  tags[RegularLong]=!engineer && route.length>=2;
  tags[engineer?EngineerArc:RegularArc]=route.via_arc;
  tags[engineer?EngineerCenter:RegularCenter]=route.via_center;
  tags[LongArc]=tags[RegularArc] && route.length>=2;
  tags[Turn]=route.turns;
  tags[EnterCamp]=to.kind==NodeKind::Camp;
  tags[LeaveCamp]=from.kind==NodeKind::Camp;
  tags[EnterHQ]=to.kind==NodeKind::HQ;
  if (state.seat_at[move.to]!=kNone) {
    tags[Contact]=true;
    tags[route.length?RailContact:RoadContact]=true;
  }
  if (to.seat!=kNone && to.seat!=from.seat)
    tags[team_of(to.seat)==team_of(state.to_move)?EnterTeam:EnterEnemy]=true;
  return tags;
}
}
