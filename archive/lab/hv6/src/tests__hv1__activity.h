#pragma once
#include "reply.h"

namespace hv {
// Simple action features are public, including the rank distribution of a
// possible victim. No piece belonging to the listener is treated as known.
struct Footprint {
  int moves=0,first=-1,last=-1,hits=0,defences=0,quiet=0,waiting=0;
  double attack_value=0,bomb=0,mine=0,threat=0,delta=0,mobility=0;
  Row selection{},last_choice{},omission{},worst_pass{},peak{},min_regret{},loss_law{},win_law{};
  double surprise=0,attack_strength=0;
  Row chosen{},regret{},missed{},high{},low{},support{},defend{},gap{},favored{};
};

// Score each hypothetical mover rank separately against the publicly
// observable target. Included losses are material and own pressure.
// The result is evidence about a player's choice, never an alternative
// game settlement or a best response on a completed hidden board.
struct ActionEvidence {
  const Config& cfg;
  std::array<Row,kNodes> p{};
  std::array<double,kSeats> flag_left{};
  const Observation& v;
  const int actor;
  ActionEvidence(const History& h,const BeliefPackage& model,const Config& c) :
    cfg(c),v(h.view),actor(v.turn) {
    const auto pub=do1::public_view(v);
    for (int n=0;n<kNodes;++n) if (const int s=pub.seat_at(n);s>=0) {
      unsigned bits=compatible_rank_mask(pub,h.shared,n);
      if (pub.rank_at(n)!=Unknown) p[n]=do1::certain(pub.rank_at(n));
      else p[n]=seat_posterior_detail::local_prior(model.prior,h.shared.origin[n],s,bits);
    }
    for (int s=0;s<kSeats;++s) {
      const int l=bd1::hq(s,0),r=bd1::hq(s,1);
      const double a=pub.seat_at(l)==s ? p[l][Flag] : 0;
      const double b=pub.seat_at(r)==s ? p[r][Flag] : 0;
      flag_left[s]=a+b>0 ? a/(a+b) : -1.;
    }
  }
  double advance(int side,int n,int r) const {
    if (r<Bomb) return 0.;
    const auto& d=v5::detail::move_dist();
    const auto& m=r==Engineer ? d.engineer : d.piece;
    const auto& c=cfg.value;
    double value=0;
    for (int s=side^1;s<kSeats;s+=2) if (flag_left[s]>=0) {
      double pressure=0;
      for (int j=0;j<2;++j) {
        const int dist=m[n][bd1::hq(s,j)];
        const double prox=dist<=3 ? c.proximity[std::max(0,dist-1)]*(r>=Regiment ? c.strong : 1.) : 0.;
        pressure+=(j ? 1-flag_left[s] : flag_left[s])*
          (prox+c.advance*std::max(0,c.distance_decay-dist)+(dist==1 ? c.threat : 0));
      }
      value=std::max(value,pressure);
    }
    return value;
  }
  Row score(int from,int to,unsigned bits) const {
    const int side=team_of(actor);
    const auto& c=cfg.value;
    const bool hit=v.seat_at(to)>=0;
    Row result{};
    const auto& q=p[to];
    Row captured{};
    if (hit) for (int d=Flag;d<RankCount;++d) if (q[d]) {
      captured[d]=c.values[d]+advance(1-side,to,d)+(d==Marshal ? cfg.exposure : 0.)+
                  (d==Flag ? 5*c.threat : 0.);
    }
    for (int a=Bomb;a<RankCount;++a) if (bits&(1u<<a)) {
      const double before=advance(side,from,a),after=advance(side,to,a);
      double delta=after-before;
      if (hit) for (int d=Flag;d<RankCount;++d) if (q[d]) {
        const auto y=resolve(a,d,cfg.rules);
        if (y!=Outcome::DefenderWins) delta+=q[d]*captured[d];
        if (y!=Outcome::AttackerWins)
          delta-=q[d]*(c.values[a]+after+(a==Marshal ? cfg.exposure : 0.));
      }
      result[a]=delta;
    }
    return result;
  }
};

struct Activity {
  std::array<Footprint,kNodes> at{};
  // Reconstruct the same public marginals an outside listener could
  // compute. No viewer rank is even available to the competing-move law.
  static Position public_position(const History& h,const BeliefPackage& model,std::array<Row,kNodes>& rows) {
    auto pub=do1::public_view(h.view);
    auto marks=h.shared;
    auto upper=pub;
    upper.viewer=pub.turn;
    for (int s=0;s<kSeats;++s) {
      if (std::find(pub.seats,pub.seats+kNodes,s)==pub.seats+kNodes) continue;
      constrain_rank_inventory(pub,marks,s);
      const auto post=seat_posterior(pub,marks,s,model.prior);
      for (int n=0;n<kNodes;++n) if (pub.seat_at(n)==s) {
        rows[n]=bd1::distribution(pub,marks,&post,n);
        const auto mask=do1::mask(rows[n]),mobile=mask&dark_proof::movable;
        upper.ranks[n]=int8_t(dark_proof::first_bit(mobile ? mobile : mask));
      }
    }
    const auto board=visible_terminal_board(upper);
    expect_value(board.has_value(),"invalid public occupancy");
    Position p{*board};
    for (int n=0;n<kNodes;++n) if (pub.seat_at(n)>=0) {
      const int id=p.board.id_at[n];
      p.p[id]=p.pub[id]=rows[n];
    }
    return p;
  }
  template<class Law,class Piece>
  void record_choice(const Law& law,const Piece& piece,Footprint& t,Move m,Outcome outcome,
                     const std::array<Row,kNodes>& rows,const Config& cfg) {
    for (int j=piece.begin;j<piece.end;++j) if (law.list[j].action.move==m) {
      const auto& action=law.list[j];
      const auto& q=action.conditional;
      t.surprise-=std::log(std::max(action.action.weight,1e-7));
      for (int r=Bomb;r<RankCount;++r) if (piece.alpha[r]>0 && q[r]>0) {
        const double change=std::log(std::clamp(q[r]/piece.alpha[r],.0001,300.));
        t.selection[r]+=change;
        t.last_choice[r]=change;
        t.peak[r]=std::max(t.peak[r],change);
        t.min_regret[r]=std::min(t.min_regret[r],change);
        if (outcome==Outcome::AttackerWins) {
          double prob=0;
          for (int d=Flag;d<RankCount;++d)
            if (resolve(r,d,cfg.rules)==outcome) prob+=rows[m.to][d];
          t.win_law[r]+=std::log(std::max(prob,1e-6));
        }
      }
      if (outcome==Outcome::DefenderWins) {
        auto& target=at[m.to];
        target.attack_strength+=worth(q,cfg);
        for (int d=Flag;d<RankCount;++d) {
          double prob=0;
          for (int r=Bomb;r<RankCount;++r) if (resolve(r,d,cfg.rules)==outcome) prob+=q[r];
          target.loss_law[d]+=std::log(std::max(prob,1e-6));
        }
      }
    }
  }
  void update_odds(const History& h,Move m,Outcome outcome,const BeliefPackage& model,const Config& cfg) {
    std::array<Row,kNodes> rows{};
    Position p=public_position(h,model,rows);
    Omission evidence{m};
    const ReplyLaw law(p,cfg,true,.50,&evidence);
    for (int i=0;i<law.size;++i) {
      const auto& piece=law.pieces[i];
      const int n=piece.node;
      auto& t=at[n];
      if (n!=m.from) {
        if (evidence.normalizer<1e-10) continue;
        for (int r=Flag;r<RankCount;++r) if (piece.alpha[r]) {
          const double ratio=evidence.likelihood[n][r]/evidence.normalizer;
          const double change=std::log(std::clamp(ratio,.002,20.));
          t.omission[r]+=change;
          t.worst_pass[r]=std::min(t.worst_pass[r],change);
        }
        continue;
      }
      record_choice(law,piece,t,m,outcome,rows,cfg);
    }
  }
  void advance(const History& before,Move m,Outcome result,const BeliefPackage& model,const Config& cfg,
               bool enhanced=false) {
    if (enhanced) update_odds(before,m,result,model,cfg);
    const ActionEvidence e(before,model,cfg);
    const auto& v=before.view;
    const int side=team_of(e.actor);
    Row played{},best_source{};
    unsigned route=0;
    int alternatives=0;
    for (int n=0;n<kNodes;++n) if (v.seat_at(n)==e.actor) {
      auto& t=at[n];
      Row best{}; best.fill(-100.);
      routes(v,e.actor,n,do1::mask(e.p[n]),[&](int to,unsigned bits) {
        const auto scores=e.score(n,to,bits);
        for (int r=Bomb;r<RankCount;++r) if (bits&(1u<<r)) best[r]=std::max(best[r],scores[r]);
        if (n==m.from) {
          ++alternatives;
          if (to==m.to) { played=scores; route=bits; }
        }
      });
      if (n==m.from) { best_source=best; continue; }
      if (*std::max_element(best.begin(),best.end())<=-99.) continue;
      ++t.waiting;
      for (int r=Bomb;r<RankCount;++r) {
        t.missed[r]+=std::clamp(best[r]-.3,0.,10.);
        t.high[r]=std::max(t.high[r],best[r]);
      }
    }
    expect_value(route!=0,"public trace route");
    settle(e,v,m,result,route,played,best_source,alternatives,side,cfg);
  }
  template<class Evidence>
  void settle(const Evidence& e,const Observation& v,Move m,Outcome result,unsigned route,const Row& played,
              const Row& best_source,int alternatives,int side,const Config& cfg) {
    auto moving=at[m.from];
    at[m.from]={};
    double top=-1e9;
    for (int r=Bomb;r<RankCount;++r) if (route&(1u<<r)) top=std::max(top,played[r]);
    const auto& q=e.p[m.to];
    if (result==Outcome::Move || result==Outcome::AttackerWins) {
      if (moving.moves++==0) moving.first=v.ply;
      moving.last=v.ply;
      moving.hits+=result==Outcome::AttackerWins;
      moving.quiet+=result==Outcome::Move;
      moving.mobility+=alternatives;
      moving.attack_value+=worth(q,cfg);
      moving.bomb+=q[Bomb];
      moving.mine+=q[Mine];
      moving.threat+=e.advance(side,m.to,Platoon);
      moving.delta+=e.advance(side,m.to,Platoon)-e.advance(side,m.from,Platoon);
      for (int r=Bomb;r<RankCount;++r) if (route&(1u<<r)) {
        moving.chosen[r]+=std::clamp(played[r],-10.,10.);
        moving.low[r]=std::min(moving.low[r],played[r]);
        moving.gap[r]+=std::clamp(top-played[r],0.,10.);
        moving.regret[r]+=std::clamp(best_source[r]-played[r],0.,10.);
        moving.favored[r]+=played[r]>top-.1;
        if (result==Outcome::AttackerWins) {
          double z=0;
          for (int d=Flag;d<RankCount;++d) if (q[d] && resolve(r,d,cfg.rules)==result) z+=q[d];
          moving.support[r]+=std::log(std::max(z,1e-5));
        }
      }
      at[m.to]=moving;
    } else if (result==Outcome::DefenderWins) {
      auto& resident=at[m.to]; ++resident.defences;
      Row tilted{};
      for (int r=Bomb;r<RankCount;++r) if (route&(1u<<r))
        tilted[r]=e.p[m.from][r]*std::exp(std::max(-10.,(played[r]-top)*1.3));
      do1::normalize(tilted,"empty attack evidence");
      for (int d=Flag;d<RankCount;++d) {
        double p=0;
        for (int r=Bomb;r<RankCount;++r) if (tilted[r] && resolve(r,d,cfg.rules)==result) p+=tilted[r];
        resident.defend[d]+=std::log(std::max(p,1e-5));
      }
    } else at[m.to]={};
  }
};

// Feature rows are made before the current decision. Only training code
// in a separate translation unit supplies the label, after replay.
constexpr int basic=42,width=54;
using Feature=std::array<float,width>;
inline Feature features(const Observation& v,const OpeningMarks& marks,const Activity& a,int n,
                        const Row& base,int r,bool dark) {
  const auto& t=a.at[n];
  const auto& origin=Board::get().node(marks.origin[n]);
  const auto& now=Board::get().node(n);
  const int seat=v.seat_at(n);
  const auto& m=v5::detail::move_dist().piece;
  int distance=99;
  for (int e=team_of(seat)^1;e<kSeats;e+=2) for (int j=0;j<2;++j)
    distance=std::min(distance,int(m[n][bd1::hq(e,j)]));
  const double turns=std::max(t.moves,1);
  const double pmax=*std::max_element(base.begin(),base.end());
  return {float(r),float(r==Engineer),float(r==Bomb),float(r==Mine),float(base[r]),
    float(pmax),float(base[Mine]),float(base[Bomb]),float(base[Marshal]),float(origin.r),float(origin.c),
    float(now.seat==seat),float(now.r),float(now.rail),float(now.kind),float(distance),
    float(t.moves),float(t.hits),float(t.defences),float(t.first),float(t.last<0 ? -1 : v.ply-t.last),
    float(t.waiting),float(t.attack_value),float(t.bomb),float(t.mine),float(t.delta),
    float(t.threat),float(t.mobility/turns),float(t.chosen[r]),float(t.low[r]),float(t.gap[r]),
    float(t.regret[r]),float(t.favored[r]/turns),float(t.missed[r]),float(t.high[r]),
    float(t.support[r]),float(t.defend[r]),float(v.ply),float(dark),float(1u&(v.revealed_flags>>seat)),
    float(t.quiet),float(t.missed[r]/std::max(t.waiting,1)),
    float(t.selection[r]),float(t.last_choice[r]),float(t.omission[r]),float(t.worst_pass[r]),
    float(t.peak[r]),float(t.min_regret[r]),float(t.loss_law[r]),float(t.win_law[r]),
    float(t.surprise),float(t.attack_strength),float(t.selection[r]+t.omission[r]),
    float(t.selection[r]+t.omission[r]+t.loss_law[r]+t.win_law[r])};
}
} // namespace hv
