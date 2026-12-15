#pragma once
#include "reply.h"

namespace hv {
// Features for a (public route, one possible mover rank) event. The
// target is always priced from the common public record. No ranks of
// other men are sampled to fill in a board.
constexpr int choice_width=40;
using ChoiceFeatures=std::array<float,choice_width>;
struct Context {
  Prices prices;
  int seat,side,live=0;
  double hit_mass=0,top=0;
  double reach[kNodes]{},power[kNodes]{};
  Context(const Position& p,const Config& cfg,const ReplyLaw& law)
    :prices(p,cfg,true),seat(p.board.to_move),side(team_of(seat)) {
    for (const auto& move:law.list) {
      if (p.board.seat_at[move.action.move.to]>=0) hit_mass+=move.action.weight;
      top=std::max(top,move.action.weight);
    }
    for (int n=0;n<kNodes;++n) {
      const int s=p.board.seat_at[n];
      if (s<0) continue;
      ++live;
      if (team_of(s)==side) continue;
      const auto& q=p.shared(n);
      routes(StateView{p.board},s,n,do1::mask(q),[&](int to,unsigned bits) {
        for (int r=Bomb;r<RankCount;++r) if (bits&(1u<<r)) {
          reach[to]+=q[r];
          power[to]+=q[r]*cfg.value.values[r];
        }
      });
    }
  }
  ChoiceFeatures get(const ReplyLaw::Piece& h,const Reply& m,const Row& base,
                     const Row& delta,int rank) {
    const auto& p=prices.pos;
    const auto& cfg=prices.cfg;
    const auto& s=p.board;
    const auto a=m.action.move;
    const auto& src=Board::get().node(a.from);
    const auto& dst=Board::get().node(a.to);
    const bool hit=s.seat_at[a.to]>=0;
    const Row empty{};
    const auto& victim=hit ? p.shared(a.to) : empty;
    const auto& prior=p.shared(a.from);
    const double x=prices.place(side,a.from,rank),y=prices.place(side,a.to,rank);
    double survives=hit ? 0 : 1,ties=0;
    if (hit) for (int d=Flag;d<RankCount;++d) if (victim[d]) {
      const auto o=resolve(rank,d,cfg.rules);
      if (o==Outcome::AttackerWins) survives+=victim[d];
      if (o==Outcome::BothRemoved) ties+=victim[d];
    }
    const double conditional=m.conditional[rank];
    return {float(rank),float(h.alpha[rank]),float(prior[rank]),float(conditional),
      float(base[rank]),float(m.action.weight),float(h.win[rank]),float(h.z[rank]),
      float(delta[rank]),float(h.top[rank]),float(h.top[rank]-delta[rank]),
      float(x),float(y),float(y-x),float(survives),float(ties),
      float(worth(victim,cfg)),float(victim[Flag]),float(victim[Mine]),float(victim[Bomb]),
      float(victim[Engineer]),float(victim[Corps]+victim[Marshal]),float(worth(prior,cfg)),
      float(prior[Engineer]),float(prior[Bomb]),float(top),float(hit_mass),
      float(reach[a.from]),float(reach[a.to]),float(power[a.from]),float(power[a.to]),
      float(dst.seat==seat),float(src.seat==seat),float(dst.r),float(src.r),float(dst.kind),
      float(m.action.route==(1u<<Engineer)),float(hit),float(live),float(s.ply)};
  }
};
} // namespace hv
