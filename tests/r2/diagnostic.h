#pragma once
#include "../../belief/repetition.h"
#include "../../sim/public_reply_history.h"
#include "../../sim/review_geometry.h"
#include "../../sim/tactical_search.h"
#include <deque>

namespace jq::r2 {
using Masks=std::array<unsigned,kNodes>;
using Threats=std::array<std::bitset<kPieces>,kPieces>;
using Distances=std::array<int,kNodes>;
constexpr unsigned engineers=1u<<Engineer;
constexpr unsigned straight=all_evidence_ranks & ~((1u<<Flag)|(1u<<Mine)|engineers);

inline Masks masks(const Observation& view,const OpeningMarks& marks) {
  Masks result{};
  for (int n=0;n<kNodes;++n) result[n]=compatible_rank_mask(view,marks,n);
  return result;
}

inline Threats threats(const State& state,Observation view,const Masks& support,const Rules& rules) {
  Threats result;
  std::vector<Move> moves;
  for (int from=0;from<kNodes;++from) {
    const int owner=view.seat_at(from);
    if (owner<0) continue;
    for (const unsigned group:{straight,engineers}) {
      const unsigned attack=support[from]&group;
      if (!attack) continue;
      view.ranks[from]=static_cast<int8_t>(group==engineers?Engineer:Platoon);
      moves.clear();
      gen_piece_moves(view,owner,from,moves);
      for (const Move move:moves) {
        if (!support[move.to]) continue;
        const auto outcomes=supported_collision_ranks(attack,support[move.to],Outcome::AttackerWins,rules);
        const auto mutual=supported_collision_ranks(attack,support[move.to],Outcome::BothRemoved,rules);
        if (outcomes.first || mutual.first) result[state.id_at[move.to]].set(state.id_at[from]);
      }
    }
  }
  return result;
}

// Same frozen-blocker routes as review_geometry, keeping each origin's distance.
inline Distances flag_paths(const Observation& view,int flag,int rank) {
  const review_geometry::FlagRouteBoard route{view,rank,flag};
  std::array<std::vector<int>,kNodes> reverse;
  std::vector<Move> moves;
  for (int from=0;from<kNodes;++from) {
    moves.clear();
    gen_piece_moves(route,0,from,moves);
    for (const Move move:moves) reverse[move.to].push_back(from);
  }
  Distances distance;
  distance.fill(review_geometry::unreachable);
  std::queue<int> pending;
  pending.push(flag);
  distance[flag]=0;
  while (!pending.empty()) {
    const int node=pending.front();
    pending.pop();
    for (const int from:reverse[node]) if (distance[from]==review_geometry::unreachable) {
      distance[from]=distance[node]+1;
      if (view.seat_at(from)==kNone) pending.push(from);
    }
  }
  return distance;
}

inline Distances flag_distances(const Observation& view,const Masks& support,const Rules& rules,int flag) {
  auto ordinary=flag_paths(view,flag,Platoon);
  const auto engineer=flag_paths(view,flag,Engineer);
  const unsigned eligible=resolve(Bomb,Flag,rules)==Outcome::DefenderWins ? straight & ~(1u<<Bomb) : straight;
  for (int n=0;n<kNodes;++n) {
    if (!(support[n]&eligible)) ordinary[n]=review_geometry::unreachable;
    if (support[n]&engineers) ordinary[n]=std::min(ordinary[n],engineer[n]);
  }
  return ordinary;
}

struct Purposes {
  bool contact=false, threat=false, approach=false, guard=false, relief=false, information=false;

  bool any() const {return contact || threat || approach || guard || relief || information;}
};

inline void flag_purposes(Purposes& result,const State& before,const State& after,
                          const Observation& a,const Observation& b,const Masks& prior,
                          const Masks& next,const Rules& rules) {
  const auto& board=Board::get();
  const int team=a.team(a.viewer);
  for (int flag=0;flag<kNodes;++flag) {
    if (prior[flag]!=(1u<<Flag) || next[flag]!=(1u<<Flag)) continue;
    const int flag_team=a.team(a.seat_at(flag));
    if (flag_team==team) {
      int guards=0;
      for (const int near:board.road(flag)) {
        guards+=int(b.team(b.seat_at(near))==team)-int(a.team(a.seat_at(near))==team);
      }
      result.guard|=guards>0;
    }
    const auto old_paths=flag_distances(a,prior,rules,flag);
    const auto new_paths=flag_distances(b,next,rules,flag);
    for (int id=0;id<kPieces;++id) {
      if (!before.alive[id] || !after.alive[id] || a.team(id/kPiecesPerSeat)==flag_team) continue;
      const int old=old_paths[before.node_of[id]], now=new_paths[after.node_of[id]];
      if (flag_team==team) result.guard|=old<now;
      else result.approach|=now<old;
    }
  }
}

inline Purposes purposes(const State& before,const State& after,const Observation& a,const Observation& b,
                         const Masks& prior,const Masks& next,const Rules& rules,StepInfo event,
                         bool& escape) {
  Purposes result;
  result.contact=event.outcome!=Outcome::Move;
  result.information=event.revealed_mask!=0;
  if (result.contact && a.rank_at(event.move.to)==Unknown) {
    const auto outcome=collision_outcome_mask(a.rank_at(event.move.from),prior[event.move.to],rules);
    result.information|=(outcome & (outcome-1))!=0;
  }
  const auto old_threat=threats(before,a,prior,rules), new_threat=threats(after,b,next,rules);
  const int mover=before.id_at[event.move.from], team=a.team(a.viewer);
  escape=after.alive[mover] && new_threat[mover].count()<old_threat[mover].count();
  for (int id=0;id<kPieces;++id) {
    if (!after.alive[id]) continue;
    if (a.team(id/kPiecesPerSeat)==team) result.relief|=old_threat[id].any() && new_threat[id].none();
    else result.threat|=(new_threat[id]&~old_threat[id]).any();
  }
  flag_purposes(result,before,after,a,b,prior,next,rules);
  return result;
}

struct MoveFacts {
  bool repeat=false, referee_repeat=false, swing=false, escape=false;
  Purposes goals;
};

struct Counts {
  int repeat=0, referee_repeat=0, swing=0, escape=0;
  void add(const MoveFacts& facts) {
    repeat+=facts.repeat;
    referee_repeat+=facts.referee_repeat;
    swing+=facts.swing;
    escape+=facts.escape;
  }
};

class Diagnostics {
  using TruthKey=tactical::detail::Key;
  struct Departure { int piece, point; };
  std::array<PublicRepetition,kSeats> public_;
  std::deque<TruthKey> truth_;
  std::array<std::deque<Departure>,kSeats> departures_;
  PublicReplyHistory evidence_;
  IdentityVisibility visibility_;

  bool record_truth(const State& state) {
    const auto key=tactical::detail::position_key(state);
    const bool repeated=std::any_of(truth_.begin(),truth_.end(),[&](const TruthKey& old) {
      return key.turn_and_out==old.turn_and_out && key.pieces==old.pieces;
    });
    if (truth_.size()==repetition_window) truth_.pop_front();
    truth_.push_back(key);
    return repeated;
  }

public:
  explicit Diagnostics(const State& opening,bool complete=true,
                       IdentityVisibility visibility=IdentityVisibility::OwnAndPublic)
    : evidence_(opening,complete),visibility_(visibility) {
    for (int seat=0;seat<kSeats;++seat) public_[seat].record(observe(opening,seat,visibility_));
    record_truth(opening);
  }

  MoveFacts advance(const State& before,const State& after,StepInfo event,const Rules& rules) {
    const int actor=event.seat, piece=before.id_at[event.move.from];
    auto& history=departures_[actor];
    const bool returned=std::any_of(history.begin(),history.end(),[&](const Departure& old) {
      return old.piece==piece && old.point==event.move.to;
    });
    if (history.size()==6) history.pop_front();
    history.push_back({piece,event.move.from});
    const auto a=observe(before,actor,visibility_), b=observe(after,actor,visibility_);
    const auto prior=masks(a,evidence_.marks());
    const auto prior_public=evidence_.marks().ranks;
    evidence_.advance_settlement(before,after,event,rules);
    const auto next=masks(b,evidence_.marks());
    MoveFacts result;
    for (int seat=0;seat<kSeats;++seat) {
      const bool repeated=public_[seat].record(seat==actor?b:observe(after,seat,visibility_));
      if (seat==actor) result.repeat=repeated;
    }
    result.referee_repeat=record_truth(after);
    result.goals=purposes(before,after,a,b,prior,next,rules,event,result.escape);
    for (int id=0;id<kPieces;++id) {
      if (!before.alive[id] || !after.alive[id]) continue;
      const auto old=prior_public[before.node_of[id]], now=evidence_.marks().ranks[after.node_of[id]];
      result.goals.information|=now && now!=old && (now&old)==now;
    }
    result.swing=returned && !result.goals.any();
    return result;
  }
};
}
