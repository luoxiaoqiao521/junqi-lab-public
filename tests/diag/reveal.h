#pragma once
// Referee-side interventions on a disposable belief copy. No player, listener,
// training label or persistent belief receives the resulting position.
#include "diagnosis.h"
#include "../hv3/belief.h"

namespace diag {
enum class Reveal { None, All, Enemy, Partner, FlagOnly, Explosives, Top, Moved, MovedTop, Wrong, FreeProbe };

struct Ladder {
  std::string name;
  Reveal mask;
  double alpha,wrong,rate;
  explicit Ladder(Arguments& args) :
    name(args.take("--mode","")),alpha(args.number("--alpha",1.,0.,1.)),
    wrong(args.number("--wrong",name=="wrong" ? -1. : 0.,0.,1.)),rate(args.number("--rate",16.,.001,1e9)) {
    const std::map<std::string,Reveal> modes={
      {"none",Reveal::None},{"all",Reveal::All},{"enemy",Reveal::Enemy},{"partner",Reveal::Partner},
      {"flag",Reveal::FlagOnly},{"mine-bomb",Reveal::Explosives},{"top",Reveal::Top},{"moved",Reveal::Moved},
      {"moved-top",Reveal::MovedTop},{"wrong",Reveal::Wrong},{"probe",Reveal::FreeProbe}};
    expect_value(modes.count(name)>0,"unknown reveal mode");
    mask=modes.at(name);
    expect_value((wrong==0 || mask==Reveal::Wrong) && (rate==16 || mask==Reveal::FreeProbe),
                 "inapplicable reveal option");
  }
};

// Stable per-origin sampling used by the archived ladder.
inline double unit(uint64_t x) {
  auto z=x+0x9e3779b97f4a7c15ull;
  z=(z^(z>>30))*0xbf58476d1ce4e5b9ull;
  z=(z^(z>>27))*0x94d049bb133111ebull;
  z^=z>>31;
  return double(z>>11)/9007199254740992.;
}

inline void blend(Row& row,int rank,double alpha) {
  for (int r=0;r<RankCount;++r) row[r]=alpha*(r==rank)+(1-alpha)*row[r];
}

inline bool selected(Reveal mask,int rank) {
  if (mask==Reveal::FlagOnly) return rank==Flag;
  if (mask==Reveal::Explosives) return rank==Mine || rank==Bomb;
  if (mask==Reveal::Top) return rank>=Division;
  return true;
}

inline void exclude(Row& row,Reveal mask) {
  Row filtered=row;
  double z=0;
  for (int r=0;r<RankCount;++r) {
    if (selected(mask,r)) filtered[r]=0;
    z+=filtered[r];
  }
  if (z>0) {
    for (auto& p:filtered) p/=z;
    row=filtered;
  }
}

inline void category(Position& root,const State& truth,int viewer,const Ladder& cfg) {
  for (int n=0;n<kNodes;++n) {
    const int seat=root.board.seat_at[n];
    if (seat<0 || seat==viewer) continue;
    const bool enemy=team_of(seat)!=team_of(viewer);
    if (cfg.mask!=Reveal::All && (cfg.mask==Reveal::Partner)==enemy) continue;
    auto& row=root.p[root.board.id_at[n]];
    const int t=truth.rank_at[n];
    if (selected(cfg.mask,t)) blend(row,t,cfg.alpha);
    else exclude(row,cfg.mask);
    root.refresh(n);
  }
}

using Labels=std::array<int,kNodes>;

// Exchange labels *within* this seat, preserving counts and the archive's
// support checks. A mid-rank piece can participate at most once.
inline void mislabel(const Position& root,const History& h,const std::vector<int>& hidden,
                     Labels& label,double wrong) {
  std::array<bool,kNodes> used{};
  for (int n:hidden) {
    const int t=label[n];
    if (used[n] || t<Division || unit(h.shared.origin[n]*7919LL+1)>=wrong) continue;
    const auto& row=root.at(n);
    if (std::accumulate(row.begin(),row.begin()+Division,0.)<=0) continue;
    int best=-1;
    double key=2;
    for (int m:hidden) {
      if (used[m] || label[m]<Engineer || label[m]>Brigade || root.at(m)[t]<=0) continue;
      const double k=unit(h.shared.origin[m]*104729LL+h.shared.origin[n]*31LL+2);
      if (k<key) { key=k; best=m; }
    }
    if (best<0) continue;
    std::swap(label[n],label[best]);
    used[best]=used[n]=true;
  }
}

inline void rebalance(Position& root,const std::vector<int>& rest,const Row& expected,const Row& shown,double alpha) {
  Row target{};
  for (int q=0;q<RankCount;++q) target[q]=std::max(expected[q]-shown[q],1e-6);
  for (int it=0;it<20;++it) {
    Row col{};
    for (int n:rest) for (int q=0;q<RankCount;++q) col[q]+=root.at(n)[q];
    for (int n:rest) {
      auto& row=root.p[root.board.id_at[n]];
      for (int q=0;q<RankCount;++q) if (row[q]>0) row[q]*=target[q]/std::max(col[q],1e-12);
      do1::normalize(row,"unrevealed mass");
    }
  }
  // Remove a fully accounted-for rank only after the support-preserving fit.
  for (int q=0;q<RankCount;++q) if (alpha==1 && shown[q]>=kRankCount[q]-1e-9) {
    for (int n:rest) {
      auto& row=root.p[root.board.id_at[n]];
      if (row[q]<=0 || row[q]>=1-1e-12) continue;
      row[q]=0;
      do1::normalize(row,"exhausted rank");
    }
  }
}

inline bool show(const Ladder& cfg,const History& h,int n,int rank) {
  switch (cfg.mask) {
    case Reveal::FreeProbe:
      return unit(h.shared.origin[n]*13LL+5)<std::min(1.,h.view.ply/(cfg.rate*kPiecesPerSeat));
    case Reveal::Moved: return h.shared.moved[n];
    case Reveal::MovedTop: return h.shared.moved[n] && rank>=Division;
    default: return rank>=Division;
  }
}

inline int reveal_seat(Position& root,const State& truth,const History& h,int seat,const Ladder& cfg) {
  std::vector<int> hidden,rest;
  Row expected{},shown{};
  Labels label{};
  for (int n=0;n<kNodes;++n) if (root.board.seat_at[n]==seat && h.view.rank_at(n)==Unknown) {
    hidden.push_back(n);
    label[n]=truth.rank_at[n];
    for (int q=0;q<RankCount;++q) expected[q]+=root.at(n)[q];
  }
  if (hidden.empty()) return 0;
  const auto saved=root.p;
  if (cfg.mask==Reveal::Wrong) mislabel(root,h,hidden,label,cfg.wrong);
  for (int n:hidden) {
    auto& row=root.p[root.board.id_at[n]];
    if (show(cfg,h,n,label[n])) {
      blend(row,label[n],cfg.alpha);
      shown[label[n]]+=cfg.alpha;
    } else {
      rest.push_back(n);
      if (cfg.mask==Reveal::Wrong) exclude(row,Reveal::Top);
    }
  }
  if (cfg.mask!=Reveal::Wrong) rebalance(root,rest,expected,shown,cfg.alpha);
  for (int n:hidden) root.refresh(n);
  try { root.constrain(seat,false); }
  catch (const std::exception&) {
    for (int n:hidden) {
      const int id=root.board.id_at[n];
      root.p[id]=saved[id];
      root.refresh(n);
    }
    return 1;
  }
  return 0;
}

inline int reveal(Position& root,const State& truth,const History& h,const Ladder& cfg) {
  if (cfg.mask==Reveal::None) return 0;
  if (cfg.mask<=Reveal::Top) {
    category(root,truth,h.view.viewer,cfg);
    return 0;
  }
  int restored=0;
  for (int s=0;s<kSeats;++s) if (team_of(s)!=team_of(h.view.viewer))
    restored+=reveal_seat(root,truth,h,s,cfg);
  return restored;
}
} // namespace diag
