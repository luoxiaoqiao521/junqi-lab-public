#pragma once
#include "../do1/screen/checks.h"

// Referee-side only. The ordinary B and L choices take their unmodified
// observation prefixes, never the output of hindsight() or a label.
namespace bl10 {
using namespace do1;
inline Position hindsight(Position p,const State& referee) {
  for (int n=0;n<kNodes;++n) if (referee.seat_at[n]>=0) {
    const int r=referee.rank_at[n];
    expect_value(p.board.seat_at[n]==referee.seat_at[n] && p.at(n)[r]>0,"unsupported truth");
    p.p[p.board.id_at[n]]=certain(r);
    p.refresh(n);
  }
  return p; // public opponent likelihood stays public
}

inline Choice oracle(const Position& p,const Settings& cfg) {
  Search search{cfg,team_of(p.board.to_move),false};
  Choice answer{};
  for (int depth=1;depth<=cfg.depth;++depth) {
    Move m;
    try {
      const auto value=search.value(p,depth,kNone,&m);
      answer.move=m; answer.depth=depth; answer.value=value;
    } catch (const v5::detail::OutOfNodes&) { break; }
  }
  expect_value(answer.depth>0 && std::isfinite(answer.value),"oracle search");
  answer.nodes=search.nodes; answer.extensions=search.extensions;
  return answer;
}

inline Action find_action(const Position& root,Move m,const Settings& cfg) {
  for (auto a:actions(root,false,cfg)) if (a.move==m) return a;
  throw std::runtime_error("missing root action");
}

// Re-score a fixed move using the same second ply and recapture as DO1.
inline double fixed(const Position& p,Action a,const Settings& cfg) {
  Search search{cfg,team_of(p.board.to_move),false};
  double q=0;
  for (const auto& b:contacts(p,a,cfg.rules))
    settle(p,a.move,b,cfg.rules,[&](const Position& child,double w) {
      ++search.nodes;
      q+=w*search.value(child,cfg.depth-1,kNone);
    });
  expect_value(std::isfinite(q) && search.nodes<=cfg.nodes,"fixed root value");
  return q;
}

inline double swing(const Position& root,Action a,int n,const Settings& cfg) {
  Row p=root.at(n);
  const auto forced=[&](int rank) {
    auto flip=root;
    flip.p[flip.board.id_at[n]]=certain(rank);
    flip.refresh(n);
    flip.constrain(flip.board.seat_at[n],false);
    return fixed(flip,a,cfg);
  };
  const auto top=std::max_element(p.begin(),p.end());
  const double first=forced(int(top-p.begin()));
  *top=0;
  const auto second=std::max_element(p.begin(),p.end());
  expect_value(*second>0,"certain piece flipped");
  return std::abs(first-forced(int(second-p.begin())));
}

template<class Visit>
inline int sensitivity(const Position& root,const Choice& b,const Settings& cfg,Visit visit) {
  const Action a=find_action(root,b.move,cfg);
  expect_value(b.depth==cfg.depth && std::abs(fixed(root,a,cfg)-b.value)<1e-7,"B fixed value parity");
  int count=0;
  for (int n=0;n<kNodes;++n) if (root.board.seat_at[n]>=0) {
    const unsigned bits=mask(root.at(n));
    if (bits&(bits-1)) { visit(n,swing(root,a,n,cfg)); ++count; }
  }
  return count;
}
}
