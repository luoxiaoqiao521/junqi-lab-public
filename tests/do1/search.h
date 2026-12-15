#pragma once
#include "chance.h"
#include <unordered_map>

namespace do1 {
// Exact expectation of V5's nearest-flag feature under independent seats.
// A retired arm contributes no target. Visible flags are point masses.
struct Flags {
  int hq[2][2]{};
  double prob[2][2]{};
  Flags(const Position& pos,int side) {
    for (int i=0;i<2;++i) {
      const int s=(side^1)+2*i;
      if (pos.board.out[s]) { prob[i][0]=1; hq[i][0]=kNone; continue; }
      for (int j=0;j<2;++j) {
        const int n=bd1::hq(s,j);
        hq[i][j]=n;
        prob[i][j]=flag_mass(pos,s,n);
      }
      const auto z=prob[i][0]+prob[i][1];
      expect_value(z>0,"missing flag mass");
      prob[i][0]/=z; prob[i][1]/=z;
    }
  }
  double pressure(int n,const Row& p,const v5::Config& cfg) const {
    const auto& dist=v5::detail::move_dist();
    const double strong=std::accumulate(p.begin()+Regiment,p.end(),0.);
    const double ordinary=p[Bomb]+p[Platoon]+p[Company]+p[Battalion]+strong;
    double total=0;
    for (int i=0;i<2;++i) for (int j=0;j<2;++j) {
      const double mass=prob[0][i]*prob[1][j];
      if (!mass) continue;
      const int a=hq[0][i],b=hq[1][j];
      const auto feature=[&](const auto& matrix,double movable,double extra) {
        const int d=std::min(a<0 ? 99 : int(matrix[n][a]),b<0 ? 99 : int(matrix[n][b]));
        return movable*cfg.advance*std::max(0,cfg.distance_decay-d)+
          (d<=3 ? cfg.proximity[std::max(0,d-1)]*(movable+extra*(cfg.strong-1)) : 0.);
      };
      total+=mass*(feature(dist.piece,ordinary,strong)+feature(dist.engineer,p[Engineer],0));
    }
    return total;
  }
};

inline double evaluate(const Position& pos,int team,const Settings& cfg,bool zero) {
  const auto& s=pos.board;
  if (s.result!=Result::Ongoing || zero) return v5::detail::evaluate(s,team,cfg.value,zero);
  const Flags flags[2]={{pos,0},{pos,1}};
  const auto& c=cfg.value;
  double score=0;
  for (int seat=0;seat<4;++seat) if (!s.out[seat] && s.flag_revealed[seat])
    score-=v5::detail::team_sign(seat,team)*cfg.exposure;
  for (int n=0;n<kNodes;++n) {
    const int seat=s.seat_at[n];
    if (seat<0) continue;
    const auto& p=pos.at(n);
    double value=std::inner_product(p.begin(),p.end(),c.values.begin(),0.);
    value+=flags[team_of(seat)].pressure(n,p,c);
    // HQs are off rail. Only road neighbours able to leave can hit them.
    if (p[Flag]>0) for (int from:Board::get().road(n)) {
      const int actor=s.seat_at[from];
      if (actor<0 || team_of(actor)==team_of(seat) || !can_leave_node(Engineer,from)) continue;
      const auto& a=pos.at(from);
      value-=c.threat*p[Flag]*std::accumulate(a.begin()+Bomb,a.end(),0.);
    }
    score+=v5::detail::team_sign(seat,team)*value;
  }
  return score;
}

struct Choice : v5::Choice {
  int extensions=0, hits=0;
};
struct Search {
  const Settings& cfg;
  int team;
  bool zero;
  int nodes=0, extensions=0,hits=0;
  std::unordered_map<uint64_t,double> table{};
  double value(const Position& pos,int depth,int recapture,Move* best=nullptr) {
    const auto& s=pos.board;
    if (s.result!=Result::Ongoing || (!depth && recapture<0)) return evaluate(pos,team,cfg,zero);
    const bool enemy=team_of(s.to_move)!=team;
    const bool quiet=depth==0;
    const double stand=quiet ? evaluate(pos,team,cfg,zero) : -1e10;
    uint64_t key=0;
    if (!best && !quiet) {
      key=mix_seed(signature(pos),depth);
      const auto old=table.find(key);
      if (old!=table.end()) { ++hits; return old->second; }
    }
    const auto moves=actions(pos,enemy,cfg);
    expect_value(!moves.empty(),"no supported move");
    double score=enemy ? 0 : stand, z=0;
    for (auto action:moves) {
      const Move m=action.move;
      if (quiet && m.to!=recapture) {
        if (enemy) { score+=action.weight*stand; z+=action.weight; }
        continue;
      }
      double sum=0;
      const bool hit=s.seat_at[m.to]>=0;
      for (const auto& b:contacts(pos,action,cfg.rules)) {
        settle(pos,m,b,cfg.rules,[&](const Position& child,double probability) {
          if (nodes==cfg.nodes) throw v5::detail::OutOfNodes{};
          ++nodes;
          if (quiet) ++extensions;
          const int extend=depth==1 && hit && child.board.seat_at[m.to]>=0 ? m.to : kNone;
          sum+=probability*value(child,std::max(0,depth-1),extend);
        });
      }
      if (enemy) { score+=action.weight*sum; z+=action.weight; }
      else if (sum>score) { score=sum; if (best) *best=m; }
    }
    if (enemy) score/=z;
    if (!best && !quiet) table.emplace(key,score);
    return score;
  }
};

inline Choice choose(const History& history,const BeliefPackage& model,const Settings& cfg,bool zero=false) {
  const auto pos=model.predict(history);
  Search search{cfg,team_of(history.view.viewer),zero};
  Choice choice{};
  for (int depth=1;depth<=cfg.depth;++depth) {
    Move m;
    try {
      const auto v=search.value(pos,depth,kNone,&m);
      expect_value(std::isfinite(v),"nonfinite score");
      choice.move=m; choice.depth=depth; choice.value=v;
    } catch (const v5::detail::OutOfNodes&) { break; }
  }
  expect_value(choice.depth>0,"budget short of depth one");
  choice.nodes=search.nodes; choice.extensions=search.extensions; choice.hits=search.hits;
  return choice;
}
}
