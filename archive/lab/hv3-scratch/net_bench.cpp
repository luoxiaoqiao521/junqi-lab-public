// Latency microbenchmark for a small NNUE-style policy/value network (random weights, cost only).
// Encoding: 129 nodes x F features per node -> accumulator H (first layer, incrementally updatable),
// value head H->32->1; policy: per candidate move [acc32, from features, to features] -> 32 -> 1.
// Usage: net_bench <H> <iterations>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <vector>

constexpr int N=129, F=24;

struct Net {
  int H;
  std::vector<float> w1,b1,w2,b2,w3,p1,pb1,p2;
  explicit Net(int h) : H(h) {
    std::mt19937 g(1); std::normal_distribution<float> d(0.f,.05f);
    auto fill=[&](std::vector<float>& v,size_t n) { v.resize(n); for (auto& x:v) x=d(g); };
    fill(w1,size_t(N)*F*H); fill(b1,H); fill(w2,size_t(H)*32); fill(b2,32); fill(w3,32);
    fill(p1,size_t(32+2*F)*32); fill(pb1,32); fill(p2,32);
  }
  // Full first layer: acc = b1 + sum over nodes and features.
  void full(const float* x,float* acc) const {
    for (int j=0;j<H;++j) acc[j]=b1[j];
    for (int i=0;i<N*F;++i) {
      const float v=x[i];
      if (v==0.f) continue;
      const float* w=&w1[size_t(i)*H];
      for (int j=0;j<H;++j) acc[j]+=v*w[j];
    }
  }
  // Incremental: one node's features change from old to new.
  void update(float* acc,int node,const float* old_f,const float* new_f) const {
    for (int k=0;k<F;++k) {
      const float dv=new_f[k]-old_f[k];
      if (dv==0.f) continue;
      const float* w=&w1[(size_t(node)*F+k)*H];
      for (int j=0;j<H;++j) acc[j]+=dv*w[j];
    }
  }
  float value(const float* acc,float* hidden) const {
    float s[32];
    for (int j=0;j<32;++j) s[j]=b2[j];
    for (int i=0;i<H;++i) {  // contiguous inner loop over outputs: vectorisable
      const float a=std::max(acc[i],0.f);
      if (a==0.f) continue;
      const float* w=&w2[size_t(i)*32];
      for (int j=0;j<32;++j) s[j]+=a*w[j];
    }
    float v=0;
    for (int j=0;j<32;++j) { hidden[j]=std::max(s[j],0.f); v+=hidden[j]*w3[j]; }
    return std::tanh(v);
  }
  float policy(const float* hidden,const float* from_f,const float* to_f) const {
    float s[32];
    for (int j=0;j<32;++j) s[j]=pb1[j];
    const auto add=[&](const float* in,int n,int offset) {
      for (int i=0;i<n;++i) {
        const float a=in[i];
        if (a==0.f) continue;
        const float* w=&p1[size_t(offset+i)*32];
        for (int j=0;j<32;++j) s[j]+=a*w[j];
      }
    };
    add(hidden,32,0); add(from_f,F,32); add(to_f,F,32+F);
    float out=0;
    for (int j=0;j<32;++j) out+=std::max(s[j],0.f)*p2[j];
    return out;
  }
};

int main(int argc,char** argv) {
  if (argc!=3) { std::puts("usage: net_bench H iterations"); return 1; }
  const int H=std::atoi(argv[1]),iters=std::atoi(argv[2]);
  Net net(H);
  std::mt19937 g(7); std::uniform_real_distribution<float> u(0,1);
  std::vector<float> x(N*F);
  for (int i=0;i<N*F;++i) x[i]=(i%F<12) ? (u(g)<.3f ? u(g) : 0.f) : (u(g)<.1f ? 1.f : 0.f);  // sparse-ish rows
  std::vector<float> acc(H),hidden(32),old_f(F),new_f(F);
  for (int k=0;k<F;++k) { old_f[k]=x[k]; new_f[k]=u(g); }
  using C=std::chrono::steady_clock;
  volatile float sink=0;
  auto t=C::now();
  for (int it=0;it<iters;++it) { net.full(x.data(),acc.data()); sink+=acc[it%H]; }
  const double full_us=std::chrono::duration<double,std::micro>(C::now()-t).count()/iters;
  t=C::now();
  for (int it=0;it<iters;++it) { net.update(acc.data(),it%N,old_f.data(),new_f.data()); net.update(acc.data(),(it+7)%N,new_f.data(),old_f.data()); sink+=acc[0]; }
  const double upd_us=std::chrono::duration<double,std::micro>(C::now()-t).count()/iters;
  t=C::now();
  for (int it=0;it<iters;++it) sink+=net.value(acc.data(),hidden.data());
  const double val_us=std::chrono::duration<double,std::micro>(C::now()-t).count()/iters;
  t=C::now();
  for (int it=0;it<iters;++it) sink+=net.policy(hidden.data(),&x[(it%N)*F],&x[((it+3)%N)*F]);
  const double pol_us=std::chrono::duration<double,std::micro>(C::now()-t).count()/iters;
  std::printf("{\"H\":%d,\"full_first_layer_us\":%.2f,\"incremental_2_nodes_us\":%.3f,\"value_head_us\":%.3f,\"policy_per_candidate_us\":%.3f,\"node_cost_us_incremental_value_plus_30_candidates\":%.2f}\n",
              H,full_us,upd_us,val_us,pol_us,upd_us+val_us+30*pol_us);
  return sink==12345.f;
}
