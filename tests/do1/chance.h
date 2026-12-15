#pragma once
#include "model.h"

namespace do1 {
struct Action {
  Move move;
  unsigned route;
  double weight;
};

inline Row routed(Row p,unsigned route) {
  for (int r=Flag;r<RankCount;++r) if (!(route&(1u<<r))) p[r]=0;
  return p;
}

// Score depends only on occupancies, public marginals and route, never
// on the listener's private rank of a possible victim.
inline double policy(const Row& attacker,const Row* target,const Settings& cfg) {
  double score=0,mass=0;
  const auto& c=cfg.value;
  for (int a=Bomb;a<RankCount;++a) if (attacker[a]) {
    mass+=attacker[a];
    if (target) for (int d=Flag;d<RankCount;++d) if ((*target)[d]) {
      const auto out=resolve(a,d,cfg.rules);
      const double gain=out==Outcome::DefenderWins ? 0 : d==Flag ? c.threat*2 : c.values[d];
      const double loss=out==Outcome::AttackerWins ? 0 : c.values[a];
      score+=attacker[a]*(*target)[d]*(gain-loss);
    }
  }
  return mass>0 ? std::exp(score/(mass*cfg.temperature)) : 0;
}

inline std::vector<Action> actions(const Position& pos,bool enemy,const Settings& cfg) {
  const auto& s=pos.board;
  std::vector<Action> result;
  for (int n=0;n<kNodes;++n) if (s.seat_at[n]==s.to_move) {
    const auto& p=pos.at(n);
    std::array<unsigned,kNodes> routes{};
    struct RouteView : StateView {
      int rank;
      int rank_at(int) const { return rank; }
    };
    // Generate both even for a known mover, so the public update never
    // learns that a straight route was taken by an engineer.
    for (int r:{Platoon,Engineer}) {
      const unsigned e=1u<<Engineer;
      const unsigned bits=r==Engineer ? e : dark_proof::movable&~e;
      visit_piece_targets(RouteView{{s},r},s.to_move,n,[&](int to){routes[to]|=bits; return false;});
    }
    for (int to=0;to<kNodes;++to) if (routes[to]) {
      const Row a=routed(p,routes[to]);
      double mass=std::accumulate(a.begin(),a.end(),0.);
      if (!mass) continue;
      if (enemy) mass*=policy(routed(pos.shared(n),routes[to]),
                               s.seat_at[to]<0 ? nullptr : &pos.shared(to),cfg);
      if (mass>0) result.push_back({{uint8_t(n),uint8_t(to)},routes[to],mass});
    }
  }
  return result;
}

// Result-only observations merge latent special classes when they have
// identical settlements. Never optimize a later action separately by a
// bomb/mine identity that a player would not have observed.
struct Contact {
  Outcome result;
  bool flag, lost_a_marshal, lost_d_marshal;
  bool operator==(const Contact& b) const {
    return result==b.result && flag==b.flag && lost_a_marshal==b.lost_a_marshal &&
           lost_d_marshal==b.lost_d_marshal;
  }
};
inline Contact classify(int a,int d,const Rules& rules) {
  if (d==Unknown) return {Outcome::Move,false,false,false};
  const auto o=resolve(a,d,rules);
  return {o,d==Flag,a==Marshal && o!=Outcome::AttackerWins,d==Marshal && o!=Outcome::DefenderWins};
}
struct Branch {
  Contact seen;
  int a,d;
  double mass=0;
  Row survivor{},public_survivor{};
  std::array<double,bd1::Classes> classes{};
};

inline std::vector<Branch> contacts(const Position& pos,Action action,const Rules& rules) {
  const auto m=action.move;
  const bool hit=pos.board.seat_at[m.to]>=0;
  std::vector<Branch> branches;
  auto collect=[&](Row a,const Row* d,bool shared) {
    normalize(a,shared ? "empty public route" : "empty personal route");
    for (int i=Bomb;i<RankCount;++i) if (a[i]) {
      for (int j=d ? Flag : Unknown;j<(d ? RankCount : Flag);++j) {
        const double weight=a[i]*(d ? (*d)[j] : 1);
        if (!weight) continue;
        auto seen=classify(i,j,rules);
        auto it=std::find_if(branches.begin(),branches.end(),[&](const Branch& b){return b.seen==seen;});
        if (it==branches.end()) {
          if (shared) continue;
          branches.push_back({seen,i,j});
          it=branches.end()-1;
        }
        if (!shared) {
          it->mass+=weight;
          if (hit) it->classes[bd1::category(i,j,seen.result)]+=weight;
          if (seen.result==Outcome::DefenderWins && j>=Bomb) it->d=j;
        }
        if (seen.result!=Outcome::BothRemoved)
          (shared ? it->public_survivor : it->survivor)[seen.result==Outcome::DefenderWins ? j : i]+=weight;
      }
    }
  };
  collect(routed(pos.at(m.from),action.route),hit ? &pos.at(m.to) : nullptr,false);
  collect(routed(pos.shared(m.from),action.route),hit ? &pos.shared(m.to) : nullptr,true);
  double total=0;
  for (auto& b:branches) {
    total+=b.mass;
    if (b.seen.result!=Outcome::BothRemoved) {
      normalize(b.survivor,"empty personal survivor");
      normalize(b.public_survivor,"empty public survivor");
    }
  }
  expect_value(std::abs(total-1)<1e-7,"chance mass");
  return branches;
}

inline double flag_mass(const Position& pos,int seat,int n) {
  return pos.board.seat_at[n]==seat ? pos.at(n)[Flag] : 0.;
}

template<class Visit>
void settle(const Position& parent,Move m,const Branch& b,const Rules& rules,Visit visit) {
  Position child=parent;
  auto& s=child.board;
  const int defender=s.seat_at[m.to];
  dark_proof::assign(s,m.from,b.a);
  if (defender>=0) dark_proof::assign(s,m.to,b.d);
  const auto event=step(s,m,rules);
  expect_value(event.outcome==b.seen.result,"collision settlement");
  if (s.seat_at[m.to]>=0) {
    const auto id=s.id_at[m.to];
    child.p[id]=b.survivor;
    child.pub[id]=b.public_survivor;
    child.refresh(m.to);
    const int seat=s.seat_at[m.to];
    if (mask(child.p[id])!=mask(parent.p[id])) child.constrain(seat,false);
    if (mask(child.pub[id])!=mask(parent.pub[id])) child.constrain(seat,true);
  }
  if (defender>=0 && !s.out[defender] && parent.shared(m.to)[Flag]>0 && s.seat_at[m.to]!=defender) {
    child.constrain(defender,false);
    child.constrain(defender,true);
  }
  for (int seat=0;seat<kSeats;++seat) if ((event.revealed_mask&(1u<<seat)) && !s.out[seat]) {
    // At most one side is hidden. Our own flag is already a point mass.
    const int l=bd1::hq(seat,0),r=bd1::hq(seat,1);
    child.constrain_reveal(seat);
    const double a=flag_mass(child,seat,l),d=flag_mass(child,seat,r);
    expect_value(a+d>0,"live flag absent");
    if (a>0 && d>0) {
      auto left=child;
      left.constrain_reveal(seat,l);
      child.constrain_reveal(seat,r);
      for (int t=0;t<kSeats;++t) if (t!=seat && (event.revealed_mask&(1u<<t)) && !s.out[t]) {
        const int n=bd1::hq(t,flag_mass(child,t,bd1::hq(t,0))==0);
        left.constrain_reveal(t,n); child.constrain_reveal(t,n);
      }
      visit(left,b.mass*a/(a+d)); visit(child,b.mass*d/(a+d));
      return;
    }
    child.constrain_reveal(seat,a>0 ? l : r);
  }
  visit(child,b.mass);
}
}
