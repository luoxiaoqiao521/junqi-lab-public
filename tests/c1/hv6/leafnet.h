#pragma once
// OL1: outcome-trained leaf value. LeafEnc encodes a position inside the search exactly like NetOrder::encode
// (per-piece history carried by piece id from the root), from the root mover's view, so training rows dumped from
// real searches and inference share one encoder. LeafModel is a flat sparse MLP ensemble; its logit is mapped into
// hand-evaluation units with the per-phase hand logistic fitted on the same training rows.
#include "netdata2.h"
#include <fstream>

namespace hv2 {
struct LeafEnc {
  std::array<float,kPieces> moved{},moves{},contacts{};
  std::array<int,kPieces> start{};
  LeafEnc(const Position& root,const History& h,const Activity& trace) {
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
};

constexpr int kLeafIn=kNodes*kNodeF2+kGlobals2;

struct LeafModel {
  int seeds=0,h1=0,h2=0;
  std::vector<float> w1,b1,w2,b2,w3,b3;  // w1 [seed][in][h1] (rows contiguous for sparse input), w2 [seed][h1][h2]
  double a[3]{},b[3]{};                    // hand logistic per phase: logit = a*hand/100 + b
  explicit LeafModel(const std::string& path) {
    std::ifstream in(path,std::ios::binary);
    int head[4]{};
    in.read(reinterpret_cast<char*>(head),sizeof head);
    expect_value(bool(in) && head[1]==kLeafIn,"leaf model header");
    seeds=head[0]; h1=head[2]; h2=head[3];
    const auto take=[&](std::vector<float>& v,size_t n) { v.resize(n); in.read(reinterpret_cast<char*>(v.data()),std::streamsize(n*sizeof(float))); };
    take(w1,size_t(seeds)*kLeafIn*h1); take(b1,size_t(seeds)*h1); take(w2,size_t(seeds)*h1*h2); take(b2,size_t(seeds)*h2);
    take(w3,size_t(seeds)*h2); take(b3,size_t(seeds));
    in.read(reinterpret_cast<char*>(a),sizeof a); in.read(reinterpret_cast<char*>(b),sizeof b);
    expect_value(bool(in),"leaf model body");
  }
  // Mean probability over seeds, returned as a logit.
  double logit(const float* x) const {
    thread_local std::vector<int> nz;
    nz.clear();
    for (int i=0;i<kLeafIn;++i) if (x[i]!=0.f) nz.push_back(i);
    double p=0;
    std::vector<float> u(static_cast<size_t>(h1)),v(static_cast<size_t>(h2));
    for (int s=0;s<seeds;++s) {
      const float* W1=w1.data()+size_t(s)*kLeafIn*h1;
      std::copy(b1.begin()+s*h1,b1.begin()+(s+1)*h1,u.begin());
      for (int i:nz) { const float xi=x[i]; const float* row=W1+size_t(i)*h1; for (int j=0;j<h1;++j) u[size_t(j)]+=xi*row[j]; }
      for (auto& z:u) z=std::max(z,0.f);
      const float* W2=w2.data()+size_t(s)*h1*h2;
      std::copy(b2.begin()+s*h2,b2.begin()+(s+1)*h2,v.begin());
      for (int j=0;j<h1;++j) { const float uj=u[size_t(j)]; if (uj==0.f) continue; const float* row=W2+size_t(j)*h2; for (int k=0;k<h2;++k) v[size_t(k)]+=uj*row[k]; }
      double o=b3[size_t(s)];
      for (int k=0;k<h2;++k) o+=double(std::max(v[size_t(k)],0.f))*w3[size_t(s)*h2+k];
      p+=1/(1+std::exp(-o));
    }
    p=std::clamp(p/seeds,1e-6,1-1e-6);
    return std::log(p/(1-p));
  }
  double hand_units(double lg,int ply) const {
    const int ph=ply<60 ? 0 : ply<160 ? 1 : 2;
    return (lg-b[ph])/a[ph]*100.;
  }
};

struct LeafNetHook final : LeafHook {
  const LeafModel& model; LeafEnc enc; int seat;
  std::vector<float> x;
  LeafNetHook(const LeafModel& m,const Position& root,const History& h,const Activity& trace,int s)
    : model(m),enc(root,h,trace),seat(s),x(static_cast<size_t>(kLeafIn)) {}
  double leaf(const Position& p,double) override {
    enc.encode(p,seat,x.data(),x.data()+size_t(kNodes)*kNodeF2);
    return model.hand_units(model.logit(x.data()),p.board.ply);
  }
};
} // namespace hv2
