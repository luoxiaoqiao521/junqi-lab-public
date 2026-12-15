#pragma once
#include "../search.h"
#if __has_include("../../bd3/package.h")
#include "../../bd3/package.h"
#else
#include "../../../build/do1/frozen-headers/package.h"
#endif
#ifdef DO1_BD3_WEIGHTS
#include <weights.h>
#else
namespace bd3::weights { extern const Model learned; }
#endif

namespace do1::screen {
// BD3 conditions on a proposed contact, which is available only for
// captures. Keep the pilot's unconditional model for quiet root actions.
// Descendants use the same result-only updates and public policy as B.
inline Position predict(const Position& root,const Observation& v,const bd3::History& prefix,
                        const bd3::BeliefPackage& package,Move m) {
  const auto forecast=package.predict(v,prefix,m);
  Position result=root;
  for (int n=0;n<kNodes;++n) {
    const int s=v.seat_at(n);
    if (s<0) continue;
    const auto& p=forecast.ranks[n];
    expect_value(mask(p)==mask(root.at(n)),"package changed rank support");
    if (!package.learned) {
      expect_value(p==root.at(n),"BD3 B differs from pilot B");
      continue;
    }
    auto& row=result.p[root.board.id_at[n]];
    row=p;
    if (p[Flag]>0 && mask(p)!=(1u<<Flag)) {
      const auto prob=n==bd1::hq(s,0) ? forecast.left[s] : 1-forecast.left[s];
      expect_value(prob>0 && prob<1,"bad flag head");
      row[Flag]=0;
      normalize(row,"flag alternatives");
      for (auto& x:row) x*=1-prob;
      row[Flag]=prob;
    }
  }
  // With the friendly attacker known, every defender rank maps to one
  // class. Reweight within that support to match the independent attack
  // head, retaining relative rank odds within each class. In particular
  // bomb-vs-HQ still has a latent flag branch.
  auto& target=result.p[root.board.id_at[m.to]];
  const int a=v.rank_at(m.from);
  const auto cls=[&](int d){return bd1::category(a,d,resolve(a,d,package.rules));};
  std::array<double,bd1::Classes> mass{};
  for (int d=Flag;d<RankCount;++d) mass[cls(d)]+=target[d];
  for (int k=0;k<bd1::Classes;++k)
    expect_value((mass[k]>0)==(forecast.outcome[k]>0),"collision support drift");
  if (package.learned) {
    for (int d=Flag;d<RankCount;++d) if (target[d]) target[d]*=forecast.outcome[cls(d)]/mass[cls(d)];
    normalize(target,"attack probabilities");
  } else expect_value(mass==forecast.outcome,"BD3 B differs from pilot combat");
  return result;
}

struct Decision {
  Choice choice{};
  int queries=0;
};

// Root-only hook. Iterative deepening, node charging, extension and all
// recursive evaluations match the pilot. Never mutate the real prefix.
inline Decision select(const History& h,const bd3::History& prefix,const BeliefPackage& base,
                       const Settings& cfg,bool learned,bool zero=false) {
  const auto root=base.predict(h);
  const bd3::BeliefPackage package{base.prior,cfg.rules,false,learned ? &bd3::weights::learned : nullptr};
  Search search{cfg,team_of(h.view.viewer),zero};
  const auto moves=actions(root,false,cfg);
  std::vector<Position> proposed;
  for (auto a:moves) if (h.view.seat_at(a.move.to)>=0)
    proposed.push_back(predict(root,h.view,prefix,package,a.move));
  Choice answer{};
  for (int depth=1;depth<=cfg.depth;++depth) {
    Move best;
    double high=-1e10;
    size_t index=0;
    try {
      for (auto a:moves) {
        const auto m=a.move;
        const bool hit=h.view.seat_at(m.to)>=0;
        const auto& pos=hit ? proposed.at(index++) : root;
        double sum=0;
        for (const auto& b:contacts(pos,a,cfg.rules))
          settle(pos,m,b,cfg.rules,[&](const Position& child,double mass) {
            if (search.nodes==cfg.nodes) throw v5::detail::OutOfNodes{};
            ++search.nodes;
            const int extend=depth==1 && hit && child.board.seat_at[m.to]>=0 ? m.to : kNone;
            sum+=mass*search.value(child,depth-1,extend);
          });
        expect_value(std::isfinite(sum),"nonfinite action value");
        if (sum>high) { high=sum; best=m; }
      }
      answer.move=best; answer.depth=depth; answer.value=high;
    } catch (const v5::detail::OutOfNodes&) { break; }
  }
  expect_value(answer.depth>0,"incomplete root");
  answer.nodes=search.nodes; answer.extensions=search.extensions; answer.hits=search.hits;
  return {answer,int(proposed.size())};
}

inline void advance(bd3::History& prefix,const Observation& before,const History& next,
                    Move m,Outcome outcome,const Rules& rules) {
  prefix.advance(before,next.view,m,outcome,rules);
  // The pilot also rules out a flag casualty when the victim is still
  // live. Apply that same public evidence to the package history.
  prefix.marks=next.personal;
}
}
