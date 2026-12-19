#pragma once
// Expert-iteration data: observation-only encoding of a decision (viewer-relative, rotated so the
// viewer's seat is canonical) plus candidate-move features. Labels are added by the referee-side dumper.
#include "player.h"
#include <map>

namespace hv2 {
constexpr int kNodeFeatures=24, kGlobals=8;
constexpr int kPosCols=8+kNodes*kNodeFeatures+kGlobals;   // header + nodes + globals
constexpr int kCandCols=12;

// rot[v][n]: node index after rotating the board so seat v sits where seat 0 is.
struct Rotation {
  std::array<std::array<int,kNodes>,kSeats> rot{};
  Rotation() {
    const auto& B=Board::get();
    std::map<std::pair<int,int>,int> at;
    for (int n=0;n<kNodes;++n) at[{B.node(n).gr,B.node(n).gc}]=n;
    for (int v=0;v<kSeats;++v) {
      int chosen=-1;
      for (int k=0;k<4 && chosen<0;++k) {
        bool ok=true;
        for (int n=0;n<kNodes && ok;++n) {
          const auto& x=B.node(n);
          int r=x.gr,c=x.gc;
          for (int t=0;t<k;++t) { const int nr=c,nc=16-r; r=nr; c=nc; }
          const auto it=at.find({r,c});
          if (it==at.end()) { ok=false; break; }
          if (x.seat>=0) ok=it->second==B.seat_node((x.seat-v+kSeats)%kSeats,x.r,x.c);
        }
        if (ok) chosen=k;
      }
      expect_value(chosen>=0,"no board rotation for viewer");
      for (int n=0;n<kNodes;++n) {
        const auto& x=B.node(n);
        int r=x.gr,c=x.gc;
        for (int t=0;t<chosen;++t) { const int nr=c,nc=16-r; r=nr; c=nc; }
        rot[v][n]=at.at({r,c});
      }
    }
  }
  static const Rotation& get() { static const Rotation r; return r; }
};

inline double top_mass(const Row& r) { return r[Division]+r[Corps]+r[Marshal]; }

// Per-square features in the viewer's frame; writes kNodes*kNodeFeatures floats at out (rotated order).
inline void encode_nodes(const Position& root,const History& h,const Activity& trace,float* out) {
  const int v=h.view.viewer;
  const auto& B=Board::get();
  const auto& rot=Rotation::get().rot[v];
  const auto& m=v5::detail::move_dist().piece;
  for (int n=0;n<kNodes;++n) {
    float* f=out+size_t(rot[n])*kNodeFeatures;
    std::fill(f,f+kNodeFeatures,0.f);
    const auto& x=B.node(n);
    f[18]=float(x.kind==NodeKind::HQ); f[19]=float(x.kind==NodeKind::Camp); f[20]=float(x.rail);
    f[21]=x.seat>=0 ? float(x.r)/5.f : -0.2f;
    int d=99;
    for (int e=team_of(v)^1;e<kSeats;e+=2) for (int j=0;j<2;++j) d=std::min(d,int(m[n][bd1::hq(e,j)]));
    f[22]=float(std::min(d,20))/10.f;
    const int s=root.board.seat_at[n];
    if (s<0) continue;
    const int rel=s==v ? 0 : s==(v^2) ? 1 : s==(v+1)%kSeats ? 2 : 3;
    f[rel]=1.f;
    const auto& r=root.at(n);
    for (int q=0;q<RankCount;++q) f[4+q]=float(r[q]);
    f[16]=float(h.shared.moved[n]);
    f[17]=float(top_mass(root.shared(n)));
    f[23]=float(std::min(trace.at[n].moves,10))/10.f;
  }
}

inline void encode_globals(const Position& root,const History& h,float* g) {
  const int v=h.view.viewer;
  g[0]=float(h.view.ply)/300.f;
  for (int k=0;k<kSeats;++k) g[1+k]=float(root.board.out[(v+k)%kSeats]);
  double mat[2]{};
  const auto& values=std::array<double,RankCount>{0,0,0,1,1,2,3,4,5,6,8,10};
  for (int n=0;n<kNodes;++n) {
    const int s=root.board.seat_at[n];
    if (s<0) continue;
    const auto& r=root.at(n);
    double x=0; for (int q=0;q<RankCount;++q) x+=r[q]*values[q];
    mat[team_of(s)==team_of(v) ? 0 : 1]+=x;
  }
  g[5]=float(mat[0]/100.); g[6]=float(mat[1]/100.); g[7]=float((mat[0]-mat[1])/50.);
}
} // namespace hv2
