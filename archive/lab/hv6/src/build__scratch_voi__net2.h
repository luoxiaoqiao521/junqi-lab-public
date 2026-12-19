#pragma once
// C++ inference for the v2 expert-iteration net (layout of net_train2.py export) and a net-only player used for
// the determinism and isolation gates. Single-threaded, fixed summation order: deterministic per binary.
#include "netdata2.h"
#include <fstream>

namespace hv2 {
struct ExNet2 {
  int nodes=0,f=0,g=0,s=0,h=0;
  std::vector<float> acc_w,acc_b,v1_w,v1_b,v2_w,v2_b,pc_w,pc_b,p1_w,p1_b,p2_w,p2_b,sq;
  explicit ExNet2(const std::string& file) {
    std::ifstream in(file,std::ios::binary);
    int magic=0;
    for (int* x:{&magic,&nodes,&f,&g,&s,&h}) in.read(reinterpret_cast<char*>(x),4);
    expect_value(bool(in) && magic==0x4E455432 && nodes==kNodes && f==kNodeF2 && g==kGlobals2 && h>0 && h<=1024,"net2 header");
    const auto rd=[&](std::vector<float>& v,size_t n) { v.resize(n); in.read(reinterpret_cast<char*>(v.data()),std::streamsize(n*4)); };
    const size_t pin=32+2*size_t(f)+2*size_t(s)+6;
    rd(acc_w,size_t(nodes)*f*h); rd(acc_b,h); rd(v1_w,size_t(h+g)*32); rd(v1_b,32); rd(v2_w,32); rd(v2_b,1);
    rd(pc_w,size_t(h+g)*32); rd(pc_b,32); rd(p1_w,pin*64); rd(p1_b,64); rd(p2_w,64); rd(p2_b,1); rd(sq,size_t(nodes)*s);
    expect_value(bool(in) && in.peek()==std::char_traits<char>::eof(),"net2 body");
  }
  static void dense(const float* in,int n,const std::vector<float>& w,const std::vector<float>& b,int out,float* y) {
    for (int j=0;j<out;++j) y[j]=b[j];
    for (int i=0;i<n;++i) {
      const float a=in[i];
      if (a==0.f) continue;
      const float* r=&w[size_t(i)*out];
      for (int j=0;j<out;++j) y[j]+=a*r[j];
    }
  }
  // Root pass: value logit and the 32-d policy context.
  float root(const float* x,const float* glob,float* ctx) const {
    std::vector<float> a(h),hg(size_t(h)+g);
    dense(x,nodes*f,acc_w,acc_b,h,a.data());
    for (int i=0;i<h;++i) hg[i]=std::max(a[i],0.f);
    for (int i=0;i<g;++i) hg[size_t(h)+i]=glob[i];
    float v1[32],pc[32];
    dense(hg.data(),h+g,v1_w,v1_b,32,v1);
    dense(hg.data(),h+g,pc_w,pc_b,32,pc);
    float value=v2_b[0];
    for (int j=0;j<32;++j) { value+=std::max(v1[j],0.f)*v2_w[j]; ctx[j]=std::max(pc[j],0.f); }
    return value;
  }
  float policy(const float* x,const float* ctx,int from,int to,const float* cx) const {
    std::vector<float> in;
    in.insert(in.end(),ctx,ctx+32);
    in.insert(in.end(),x+size_t(from)*f,x+size_t(from+1)*f);
    in.insert(in.end(),x+size_t(to)*f,x+size_t(to+1)*f);
    in.insert(in.end(),sq.begin()+size_t(from)*s,sq.begin()+size_t(from+1)*s);
    in.insert(in.end(),sq.begin()+size_t(to)*s,sq.begin()+size_t(to+1)*s);
    in.insert(in.end(),cx,cx+6);
    float y[64];
    dense(in.data(),int(in.size()),p1_w,p1_b,64,y);
    float out=p2_b[0];
    for (int j=0;j<64;++j) out+=std::max(y[j],0.f)*p2_w[j];
    return out;
  }
};

// Net-only player: argmax policy over legal root moves of the viewer's own belief position.
struct NetPlayer {
  const FrozenParts& fp;
  const ExNet2& net;
  do1::Choice choose(const Seat& seat) const {
    const auto& h=seat.history;
    auto root=fp.root(h,seat.trace);
    if (const auto* b=hv3_belief()) {
      const auto prior=fp.dark ? do2::predict(h,fp.prior) : fp.prior.predict(h);
      b->apply(root,h,seat.trace,prior,fp.dark);
    }
    std::vector<float> x(size_t(kNodes)*kNodeF2),g(kGlobals2);
    encode_nodes2(root,h,seat.trace,x.data());
    encode_globals2(root,h,g.data());
    float ctx[32];
    net.root(x.data(),g.data(),ctx);
    const auto& rot=Rotation::get().rot[h.view.viewer];
    do1::Choice best{};
    float top=-1e30f;
    for (const auto& a:do1::actions(root,false,fp.policy.cfg)) {
      const auto k=combat(root,a.move,fp.policy.cfg.rules);
      const float cx[6]={float(root.board.seat_at[a.move.to]>=0),k[0],k[1],k[2],k[3],k[4]};
      const float l=net.policy(x.data(),ctx,rot[a.move.from],rot[a.move.to],cx);
      if (l>top) { top=l; best.move=a.move; }
    }
    expect_value(top>-1e29f,"net player has no legal move");
    best.depth=1;
    return best;
  }
};
} // namespace hv2
