#pragma once
// C++ inference for the expert-iteration net (same layout as net_train.py export). Single-threaded,
// fixed summation order: deterministic for a given binary.
#include <cmath>
#include <fstream>
#include <string>
#include <vector>

namespace hv2 {
struct ExNet {
  int nodes=0,f=0,g=0,h=0;
  std::vector<float> acc_w,acc_b,v1_w,v1_b,v2_w,v2_b,p1_w,p1_b,p2_w,p2_b;
  explicit ExNet(const std::string& file) {
    std::ifstream in(file,std::ios::binary);
    int magic=0;
    in.read(reinterpret_cast<char*>(&magic),4);
    in.read(reinterpret_cast<char*>(&nodes),4); in.read(reinterpret_cast<char*>(&f),4);
    in.read(reinterpret_cast<char*>(&g),4); in.read(reinterpret_cast<char*>(&h),4);
    expect_value(bool(in) && magic==0x4E455430 && nodes==129 && f>0 && g>0 && h>0 && h<=1024,"net header");
    const auto rd=[&](std::vector<float>& v,size_t n) { v.resize(n); in.read(reinterpret_cast<char*>(v.data()),std::streamsize(n*4)); };
    const size_t ni=size_t(nodes)*f, pi=32+2*size_t(f)+1;
    rd(acc_w,ni*h); rd(acc_b,h); rd(v1_w,size_t(h+g)*32); rd(v1_b,32); rd(v2_w,32); rd(v2_b,1);
    rd(p1_w,pi*32); rd(p1_b,32); rd(p2_w,32); rd(p2_b,1);
    expect_value(bool(in) && in.peek()==std::char_traits<char>::eof(),"net body");
  }
  // Root forward: value logit and the 32-d value hidden vector (inputs: rotated node features, globals).
  double forward(const float* x,const float* glob,float* vh) const {
    std::vector<float> a(acc_b);
    for (size_t i=0;i<size_t(nodes)*f;++i) {
      const float v=x[i];
      if (v==0.f) continue;
      const float* w=&acc_w[i*h];
      for (int j=0;j<h;++j) a[j]+=v*w[j];
    }
    float s[32];
    for (int j=0;j<32;++j) s[j]=v1_b[j];
    for (int i=0;i<h+g;++i) {
      const float in=i<h ? std::max(a[i],0.f) : glob[i-h];
      if (in==0.f) continue;
      const float* w=&v1_w[size_t(i)*32];
      for (int j=0;j<32;++j) s[j]+=in*w[j];
    }
    float out=v2_b[0];
    for (int j=0;j<32;++j) { vh[j]=std::max(s[j],0.f); out+=vh[j]*v2_w[j]; }
    return out;
  }
  // Policy logit of one candidate (from/to in the rotated frame).
  double policy(const float* x,const float* vh,int from,int to,bool capture) const {
    float s[32];
    for (int j=0;j<32;++j) s[j]=p1_b[j];
    const auto add=[&](float in,int row) {
      if (in==0.f) return;
      const float* w=&p1_w[size_t(row)*32];
      for (int j=0;j<32;++j) s[j]+=in*w[j];
    };
    for (int i=0;i<32;++i) add(vh[i],i);
    for (int k=0;k<f;++k) add(x[size_t(from)*f+k],32+k);
    for (int k=0;k<f;++k) add(x[size_t(to)*f+k],32+f+k);
    add(capture ? 1.f : 0.f,32+2*f);
    float out=p2_b[0];
    for (int j=0;j<32;++j) out+=std::max(s[j],0.f)*p2_w[j];
    return out;
  }
};
} // namespace hv2
