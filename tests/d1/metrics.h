#pragma once
#include "../../sim/public_reply_history.h"
#include "../../sim/tactical_search.h"
#include <deque>

namespace d1 {
using namespace jq;
constexpr int unreachable=kNodes+1;
constexpr int leading=15;
constexpr uint64_t nodes=250000;
constexpr std::array<int,RankCount> weights{0,3,6,2,1,2,3,4,5,6,8,10};

struct RouteView {
  const State& state;
  int side, rank;
  bool through_enemy;
  int seat_at(int n) const {
    const int seat=state.seat_at[n];
    if (through_enemy && seat>=0 && team_of(seat)!=side && state.rank_at[n]!=Flag) return kNone;
    return seat;
  }
  int rank_at(int) const { return rank; }
  int team(int seat) const { return team_of(seat); }
};

using Distances=std::array<int,kNodes>;

// On each frozen board compute reverse distances from one flag. Other
// occupancies remain fixed and a move into any HQ ends that piece's route.
inline Distances route_distances(const RouteView& view,int flag) {
  std::array<std::vector<int>,kNodes> reverse;
  std::vector<Move> moves;
  const auto& s=view.state;
  for (int n=0;n<kNodes;++n) {
    const int occupant=view.seat_at(n);
    if (occupant>=0 && (team_of(occupant)!=view.side ||
        !can_leave_node(s.rank_at[n],n) || (s.rank_at[n]==Engineer)!=(view.rank==Engineer))) continue;
    moves.clear();
    gen_piece_moves(view,view.side,n,moves);
    for (const auto m:moves) {
      const auto target=view.seat_at(m.to);
      if (m.to==flag || target==kNone) reverse[m.to].push_back(n);
    }
  }
  Distances out;
  out.fill(unreachable);
  out[flag]=0;
  std::array<int,kNodes> queue{};
  int count=1;
  queue[0]=flag;
  for (int i=0;i<count;++i) {
    const auto n=queue[i];
    for (const auto pred:reverse[n]) if (out[pred]==unreachable) {
      out[pred]=out[n]+1;
      queue[count++]=pred;
    }
  }
  return out;
}

struct Routes {
  // Indexed by flag owner and physical piece identity. No identities are exported.
  std::array<std::array<int,kPieces>,kSeats> distances{};
  std::array<int,kSeats> guards{};

  explicit Routes(const State& s,bool through_enemy=false) {
    for (auto& row:distances) row.fill(unreachable);
    for (int flag=0;flag<kNodes;++flag) if (s.rank_at[flag]==Flag) {
      const int owner=s.seat_at[flag], side=1-team_of(owner);
      for (auto adj:Board::get().road(flag))
        guards[owner]+=s.seat_at[adj]>=0 && team_of(s.seat_at[adj])!=side;
      for (int rank:{Platoon,Engineer}) {
        const auto distance=route_distances({s,side,rank,through_enemy},flag);
        for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0 && team_of(s.seat_at[n])==side &&
            can_leave_node(s.rank_at[n],n) && (s.rank_at[n]==Engineer)==(rank==Engineer))
          distances[owner][s.id_at[n]]=distance[n];
      }
    }
  }

  bool reachable() const {
    for (const auto& row:distances)
      if (std::any_of(row.begin(),row.end(),[](int dist){return dist<unreachable;})) return true;
    return false;
  }
};

inline int material(const State& s) {
  int diff=0;
  for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0)
    diff+=(team_of(s.seat_at[n])==0 ? 1 : -1)*weights[s.rank_at[n]];
  return diff;
}

inline bool public_equal(const Observation& a,const Observation& b) {
  return a.turn==b.turn && std::equal(std::begin(a.seats),std::end(a.seats),b.seats) &&
      std::equal(std::begin(a.ranks),std::end(a.ranks),b.ranks);
}

inline bool referee_equal(const State& a,const State& b) {
  const auto left=tactical::detail::position_key(a), right=tactical::detail::position_key(b);
  return left.pieces==right.pieces && left.turn_and_out==right.turn_and_out;
}

inline bool takes(int attacker,int target,const Rules& rules) {
  const auto result=resolve(attacker,target,rules);
  return result==Outcome::AttackerWins || result==Outcome::BothRemoved;
}

inline std::array<int,kNodes> pressure(const Observation& view,const OpeningMarks& marks,const Rules& rules) {
  std::array<int,kNodes> count{};
  std::vector<Move> moves;
  auto trial=view;
  for (int n=0;n<kNodes;++n) {
    const int seat=view.seat_at(n);
    if (seat<0 || team_of(seat)==team_of(view.viewer)) continue;
    const unsigned ranks=compatible_rank_mask(view,marks,n);
    std::bitset<kNodes> possible;
    for (int form:{Platoon,Engineer}) {
      unsigned attackers=0;
      for (int r=Bomb;r<RankCount;++r)
        if ((r==Engineer)==(form==Engineer)) attackers|=ranks&(1u<<r);
      if (!attackers) continue;
      moves.clear();
      trial.ranks[n]=static_cast<int8_t>(form);
      gen_piece_moves(trial,seat,n,moves);
      for (Move m:moves) if (view.seat_at(m.to)>=0) {
        const unsigned defenders=compatible_rank_mask(view,marks,m.to);
        for (int a=Bomb;a<RankCount;++a) if (attackers&(1u<<a))
          for (int d=Flag;d<RankCount;++d) if ((defenders&(1u<<d)) && takes(a,d,rules))
            possible.set(m.to);
      }
    }
    trial.ranks[n]=view.ranks[n];
    for (int target=0;target<kNodes;++target) count[target]+=possible[target];
  }
  return count;
}

using Threats=std::array<std::bitset<kPieces>,kPieces>;

inline Threats threats(const State& s,int side,const Rules& rules) {
  Threats result;
  std::vector<Move> moves;
  for (int seat=side;seat<kSeats;seat+=2) {
    gen_moves(StateView{s},seat,moves);
    for (Move m:moves) if (s.seat_at[m.to]>=0 && takes(s.rank_at[m.from],s.rank_at[m.to],rules))
      result[s.id_at[m.from]].set(s.id_at[m.to]);
  }
  return result;
}

enum Purpose : unsigned { Attack=1, Threat=2, FlagPush=4, Guard=8, Escape=16, Probe=32, Shift=64, Relief=128 };

inline unsigned route_purpose(const Routes& before,const Routes& after,int side) {
  unsigned mask=0;
  for (int flag=0;flag<kSeats;++flag) {
    const bool own=team_of(flag)==side;
    if (own && after.guards[flag]>before.guards[flag]) mask|=Guard;
    for (int id=0;id<kPieces;++id) {
      const int old=before.distances[flag][id], now=after.distances[flag][id];
      if (own && old<now) mask|=Guard;
      if (!own && now<old) mask|=FlagPush;
    }
  }
  return mask;
}
}
