#pragma once
#include "search.h"

namespace forge {
// Exact finite-horizon AND/OR search. Saving the flag requires the seat to remain in play.
// Both sides may choose ANY legal reply, including a sacrifice or a win elsewhere.
struct Defence {
  int owner,target,deadline,left;
  const std::vector<Move>* plan=nullptr;
  bool shortcuts=false;
  bool hit(const State& s) const {
    // Flags are in non-rail HQs. Only a legal road step can reach one.
    require(!Board::get().node(target).rail,"unexpected rail HQ");
    for (int n:Board::get().road(target))
      if (s.seat_at[n]==s.to_move && can_leave_node(s.rank_at[n],n)) return true;
    return false;
  }
  bool multiple_movers(const State& s) const {
    int count=0;
    for (int i=owner*kPiecesPerSeat;i<(owner+1)*kPiecesPerSeat;++i)
      if (s.alive[i] && can_leave_node(s.rank_of[i],s.node_of[i]) && ++count>=2) return true;
    return false;
  }
  std::vector<Move> ordered(const State& s) const {
    std::vector<Move> moves; legal_moves(s,moves);
    const auto& road=dist().d;
    auto key=[&](Move m) {
      return (m.to==target ? 1000 : 0)+(s.seat_at[m.to]>=0 ? 8 : 0)-4*road[m.to][target];
    };
    std::stable_sort(moves.begin(),moves.end(),[&](Move a,Move b){return key(a)>key(b);});
    return moves;
  }
  bool saves(const State& s,Move m) {
    if (left<=0) throw OutOfNodes{};
    --left;
    auto c=s; step(c,m,cfg.rules);
    if (c.out[owner]) return false;
    if (c.ply>=deadline || c.result!=Result::Ongoing) return true;
    const bool defence=team_of(c.to_move)==team_of(owner);
    if (shortcuts && !defence && hit(c)) return false;
    // On the final enemy ply a single collision cannot exhaust two movable pieces.
    if (shortcuts && !defence && cfg.rules.eliminate_exhausted_movers && c.ply+1==deadline && multiple_movers(c)) return true;
    const auto legal=ordered(c);
    if (!defence && plan) {
      // A restricted attacker can disprove a rescue, but cannot certify one.
      const auto planned=(*plan)[c.ply];
      auto it=std::find(legal.begin(),legal.end(),planned);
      return saves(c,it==legal.end() ? legal.front() : *it);
    }
    for (auto reply:legal) if (saves(c,reply)==defence) return defence;
    return !defence;
  }
};

// Use only a visible position. A timed-out proof cannot replace a move.
struct BombReview {
  int owner=-1,target=-1,reserve=0;
  std::vector<Move> legal;
  void prepare(const State& s,int budget) {
    legal_moves(s,legal);
    if (std::none_of(legal.begin(),legal.end(),[&](Move m){return s.rank_at[m.from]==Bomb;})) return;
    const auto flag=flags(s);
    int nearest=pos(fifth(),"bomb_radius")+1;
    for (int seat:{int(s.to_move),(s.to_move+2)%kSeats}) if (!s.out[seat] && flag[seat]>=0) {
      for (int n=0;n<kNodes;++n) {
        const int enemy=s.seat_at[n];
        if (enemy<0 || s.out[enemy] || team_of(enemy)==team_of(seat) || !can_leave_node(s.rank_at[n],n)) continue;
        const int distance=dist().d[n][flag[seat]];
        if (distance<nearest) {
          nearest=distance; owner=seat; target=flag[seat];
        }
      }
    }
    if (owner>=0) reserve=budget*pos(fifth(),"bomb_percent",99)/100;
  }
  int review(const State& s,Move& chosen,uint64_t& replacements) const {
    Defence tree{owner,target,s.ply+pos(fifth(),"bomb_plies",8),reserve,nullptr,true};
    try {
      if (!tree.saves(s,chosen)) {
        for (Move m:legal) {
          if (m==chosen || (s.rank_at[m.from]!=Bomb && s.rank_at[chosen.from]!=Bomb)) continue;
          if (tree.saves(s,m)) { chosen=m; ++replacements; break; }
        }
      }
    } catch (const OutOfNodes&) { /* leave the searched move unchanged */ }
    return reserve-tree.left;
  }
};
} // namespace forge
