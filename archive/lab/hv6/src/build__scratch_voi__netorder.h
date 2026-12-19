#pragma once
// Usefulness gate: rank our own moves at internal search nodes with the generation-0 net (net2.h). Positions inside
// the tree are encoded like the root; per-piece history (moved, move count, contacts) is carried by piece id.
#include "net2.h"

namespace hv2 {
struct NetOrder final : NetRank {
  const ExNet2& net;
  const Rules& rules;
  std::array<float,kPieces> moved{},moves{},contacts{};
  std::array<int,kPieces> start{};
  NetOrder(const ExNet2& n,const Rules& r,const Position& root,const History& h,const Activity& trace) : net(n),rules(r) {
    start.fill(-1);
    for (int x=0;x<kNodes;++x) if (root.board.seat_at[x]>=0) {
      const int id=root.board.id_at[x];
      start[id]=x; moved[id]=float(h.shared.moved[x]);
      moves[id]=float(std::min(trace.at[x].moves,10))/10.f;
      contacts[id]=float(std::min(trace.at[x].hits+trace.at[x].defences,5))/5.f;
    }
  }
  void encode(const Position& p,int seat,float* x,float* g) const {
    const auto& rot=Rotation::get().rot[seat];
    std::fill(x,x+size_t(kNodes)*kNodeF2,0.f);
    double mat[2]{};
    static const double values[RankCount]={0,0,0,1,1,2,3,4,5,6,8,10};
    for (int n=0;n<kNodes;++n) {
      const int s=p.board.seat_at[n];
      if (s<0) continue;
      float* f=x+size_t(rot[n])*kNodeF2;
      f[s==seat ? 0 : s==(seat^2) ? 1 : s==(seat+1)%kSeats ? 2 : 3]=1.f;
      const auto& r=p.at(n);
      for (int q=0;q<RankCount;++q) { f[4+q]=float(r[q]); mat[team_of(s)==team_of(seat) ? 0 : 1]+=r[q]*values[q]; }
      const auto& pub=p.shared(n);
      f[16]=float(pub[Flag]); f[17]=float(pub[Mine]); f[18]=float(pub[Bomb]); f[19]=float(pub[Engineer]); f[20]=float(top_mass(pub));
      const int id=p.board.id_at[n];
      f[21]=std::max(moved[id],float(start[id]>=0 && start[id]!=n));
      f[22]=moves[id]; f[23]=contacts[id];
    }
    g[0]=float(p.board.ply)/300.f;
    for (int k=0;k<kSeats;++k) {
      const int s=(seat+k)%kSeats;
      g[1+k]=float(p.board.out[s]); g[5+k]=float(p.board.flag_revealed[s]); g[10+k]=float(p.board.to_move==s);
    }
    g[9]=float(std::min(p.board.no_progress,70))/70.f;
    g[14]=float(mat[0]/100.); g[15]=float(mat[1]/100.); g[16]=float((mat[0]-mat[1])/50.);
  }
  void rank(const Position& p,int seat,std::vector<Reply>& list) const override {
    std::vector<float> x(size_t(kNodes)*kNodeF2),g(kGlobals2);
    encode(p,seat,x.data(),g.data());
    float ctx[32];
    net.root(x.data(),g.data(),ctx);
    const auto& rot=Rotation::get().rot[seat];
    for (auto& m:list) {
      const auto k=combat(p,m.action.move,rules);
      const float cx[6]={float(p.board.seat_at[m.action.move.to]>=0),k[0],k[1],k[2],k[3],k[4]};
      m.action.weight=net.policy(x.data(),ctx,rot[m.action.move.from],rot[m.action.move.to],cx);
    }
  }
};
} // namespace hv2
