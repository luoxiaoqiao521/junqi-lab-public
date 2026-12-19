#pragma once
#include "player.h"

namespace hv {
// Called by the offline benchmark only, AFTER all three policies have
// answered for a position in an already completed training game.
struct DecisionAudit {
  int roots=0,plain_changed=0,changed=0,transition[4]{},outcomes[2][4]{};
  int events=0,nontrivial=0;
  double rank_nll[2]{},contact_nll[2]{},brier[2]{};
  void assess(const State& s,const Seat& seat,const Policy& p,Move chosen,Move reference) {
    // Hold everything except rank refinement fixed for this contrast.
    const Policy base{p.cfg,p.prior,p.weights,p.dark,p.variant,0.};
    const auto alt=seat.choose(base).move;
    ++roots; plain_changed+=!(alt==reference);
    expect_value(is_legal(s,alt) && is_legal(s,chosen),"illegal alternative");
    if (chosen==alt) return;
    ++changed;
    const int old_hit=s.seat_at[alt.to]>=0,new_hit=s.seat_at[chosen.to]>=0;
    ++transition[2*old_hit+new_hit];
    if (!old_hit && !new_hit) return;
    const auto& h=seat.history;
    const auto prior=p.dark ? do2::predict(h,p.prior) : p.prior.predict(h);
    auto corrected=prior;
    refine(corrected,h,seat.trace,p.weights,p.dark,p.shrink);
    const Move moves[]={alt,chosen};
    for (int i=0;i<2;++i) {
      const auto m=moves[i];
      State after=s;
      const auto y=step(after,m,p.cfg.rules).outcome;
      ++outcomes[i][int(y)];
      if (y==Outcome::Move) continue;
      ++events;
      const auto& q=prior.at(m.to);
      if (*std::max_element(q.begin(),q.end())>=1.-1e-9 || q[Flag]>0) continue;
      ++nontrivial;
      const int attacker=h.view.rank_at(m.from),truth=s.rank_at[m.to];
      expect_value(attacker>=Bomb && h.view.rank_at(m.to)==Unknown,"misclassified attack");
      for (int version=0;version<2;++version) {
        const auto& row=version ? corrected.at(m.to) : q;
        double result[4]{};
        for (int d=Flag;d<RankCount;++d) if (row[d])
          result[int(resolve(attacker,d,p.cfg.rules))]+=row[d];
        expect_value(row[truth]>0 && result[int(y)]>0,"label outside attack support");
        rank_nll[version]-=std::log(row[truth]);
        contact_nll[version]-=std::log(result[int(y)]);
        for (int k=1;k<=3;++k) {
          const double error=result[k]-int(k==int(y));
          brier[version]+=error*error;
        }
      }
    }
  }
  void add(const DecisionAudit& x) {
    roots+=x.roots; changed+=x.changed; plain_changed+=x.plain_changed;
    events+=x.events; nontrivial+=x.nontrivial;
    for (int j=0;j<4;++j) transition[j]+=x.transition[j];
    for (int i=0;i<2;++i) {
      for (int j=0;j<4;++j) outcomes[i][j]+=x.outcomes[i][j];
      rank_nll[i]+=x.rank_nll[i]; contact_nll[i]+=x.contact_nll[i]; brier[i]+=x.brier[i];
    }
  }
  void print() const {
    expect_value(nontrivial>0 && std::accumulate(transition,transition+4,0)==changed,"missing divergent attacks");
    std::cout<<",\"audit\":{\"roots\":"<<roots<<",\"plain_vs_champ\":"<<plain_changed
             <<",\"different\":"<<changed<<",\"attacks\":"<<events<<",\"scored\":"<<nontrivial
             <<",\"transition\":[";
    for (int j=0;j<4;++j) std::cout<<(j ? "," : "")<<transition[j];
    std::cout<<"],\"models\":[";
    for (int i=0;i<2;++i) {
      std::cout<<(i ? "," : "")<<"{\"rank_nll\":"<<rank_nll[i]/nontrivial
               <<",\"collision_nll\":"<<contact_nll[i]/nontrivial
               <<",\"brier\":"<<brier[i]/nontrivial<<",\"one_step\":[";
      for (int j=0;j<4;++j) std::cout<<(j ? "," : "")<<outcomes[i][j];
      std::cout<<"]}";
    }
    std::cout<<"]}";
  }
};
} // namespace hv
