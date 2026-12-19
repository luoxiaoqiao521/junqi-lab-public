#pragma once
// Native reproduction of tape.py. Only personal observations and the public
// event stream enter this file. No game key or replay access is needed.
namespace b7 { inline thread_local int fallbacks=0; }
#ifdef B7_OBSERVE_CATCH
#include <b7_raw_checked.h>
#else
#include "raw.h"
#endif
#include "../../../archive/lab/codex-6h/run/joint_model.h"

namespace b7 {
constexpr int Dim=566, Width=64, Tokens=75, Window=8, EventSize=25, Steps=12;
using Input=JVec<Dim>;
using Prob=JVec<RankCount>;
using Rows=std::array<Prob,Tokens>;
using LogEdges=std::array<JVec<Tokens>,Tokens>;
using Inputs=std::array<Input,Tokens>;

struct View : Seat {
  Own own;
  Trace path;
  explicit View(const Observation& v) : Seat(v,true),own(own_start(v)) {}
  void advance(const Observation& o,Move m,Outcome y,const Policy& policy) {
    Seat::advance(o,m,y,policy);
    path.advance(o,m,y);
  }
};

inline void descriptor(Input& x,const Root& root,int i,int ply) {
  const auto& a=root.info[i];
  const auto& g=Board::get().node(a[1]);
  std::copy_n(root.live[i].begin(),314,x.begin());
  const float props[]={float(a[0]>=0),float(a[0]>=0 && a[4]>=0),float(a[5]),float(a[3]>0),
    float(std::log1p(a[3])),float(a[6]>=0),float(a[7]),float(g.r),float(g.c),float(g.rail),
    float(g.kind==NodeKind::HQ),float(ply)};
  std::copy_n(props,12,x.begin()+314);
  for (int r=0;r<RankCount;++r) x[326+r]=float((a[2]&(1<<r))!=0);
  x[338+i/K]=1.f;
  x[341+i%K]=1.f;
}

inline void proximity(LogEdges& graph,const Root& root) {
  const auto& dist=v5::detail::move_dist();
  for (int i=0;i<Tokens;++i) for (int j=0;j<Tokens;++j) {
    const int n=root.info[i][0],m=root.info[j][0];
    const bool live=n>=0 && m>=0;
    float prior=i/K==j/K ? std::log(3.f) : 0.f;
    if (live && dist.engineer[n][m]==1) prior=std::log(3.f);
    if (live && dist.piece[n][m]==1) prior=std::log(9.f);
    graph[i][j]=prior;
  }
}

inline void add_event(float* dest,const Event& e,int age,int t,bool attacker,int peer,int known,int owner) {
  const auto& a=Board::get().node(e[2]);
  const auto& b=Board::get().node(e[3]);
  const int distance=std::clamp(int(v5::detail::move_dist().piece[e[2]][e[3]]),0,10);
  const float values[]={1.f,float(attacker),float(peer>=0),float(e[4]==1),float(e[4]==2),float(e[4]==3),
    float(std::log1p(age)),float(std::log1p(t)),float(distance),float(a.r),float(a.c),float(b.r),float(b.c),
    float(a.seat==owner),float(b.seat==owner),float(b.seat<0),float(a.rail),float(b.rail),float(b.kind==NodeKind::Camp),
    float(known>=0),float(known),float(known>=9),float(known==2),float(known==1),float(peer>=75)};
  static_assert(sizeof(values)==EventSize*sizeof(float));
  std::copy_n(values,EventSize,dest);
}

inline void public_inputs(Inputs& x,LogEdges& graph,const Root& root,const View& view) {
  const int viewer=view.history.view.viewer,ply=view.history.view.ply;
  int used[Tokens]{};
  for (int i=0;i<Tokens;++i) descriptor(x[i],root,i,ply);
  proximity(graph,root);
  for (int t=ply-1;t>=0;--t) {
    const auto& e=view.path.events[t];
    for (int role=0;role<2;++role) {
      const int i=relative(e[role],viewer),peer=relative(e[1-role],viewer);
      if (i<0 || i>=Tokens || used[i]>=Window) continue;
      const int known=peer>=0 ? root.info[peer][4] : -1;
      const int owner=Board::get().node(root.info[i][1]).seat;
      add_event(x[i].data()+366+EventSize*used[i]++,e,ply-t,t,role==0,peer,known,owner);
      if (peer>=0 && peer<Tokens)
        graph[i][peer]=std::log(e[4]==3 ? 150.f : role==0 ? 75.f : 50.f);
    }
  }
}

inline bool hidden(const Token& t) { return t[0]>=0 && t[4]<0; }
inline float sum_row(const Prob& p) { return std::accumulate(p.begin(),p.end(),0.f); }

inline void casualty_prior(Rows& p,const Root& root,int first,const Prob& stock) {
  Prob remaining=stock;
  int lost[K]{},n=0;
  for (int i=first;i<first+K;++i) {
    const auto& t=root.info[i];
    if (!t[5]) {
      for (int r=0;r<RankCount;++r) p[i][r]=stock[r]/25.f;
      continue;
    }
    if (t[0]<0) {
      expect_value(!(t[2]&(1<<Flag)),"active seat lost flag");
      lost[n++]=i;
      for (int r=0;r<RankCount;++r) p[i][r]=float((t[2]&(1<<r))!=0);
    } else {
      if (hidden(t)) std::copy_n(root.live[i].begin(),RankCount,p[i].begin());
      else p[i][t[4]]=1.f;
      for (int r=0;r<RankCount;++r) remaining[r]-=p[i][r];
    }
  }
  for (int it=0;n && it<Steps;++it) {
    Prob col{};
    for (int k=0;k<n;++k) for (int r=0;r<RankCount;++r) col[r]+=p[lost[k]][r];
    for (int r=0;r<RankCount;++r) col[r]=std::max(remaining[r],1e-5f)/std::max(col[r],1e-9f);
    for (int k=0;k<n;++k) {
      auto& row=p[lost[k]];
      for (int r=0;r<RankCount;++r) row[r]*=col[r];
      const float z=std::max(sum_row(row),1e-12f);
      for (auto& v:row) v/=z;
    }
  }
}

inline Rows rank_bases(const Root& root,const Prob& stock) {
  Rows p{};
  for (int first=0;first<Tokens;first+=K) casualty_prior(p,root,first,stock);
  for (const auto& a:p) expect_value(std::abs(sum_row(a)-1.f)<1e-5f,"base probability mass");
  return p;
}
} // namespace b7
