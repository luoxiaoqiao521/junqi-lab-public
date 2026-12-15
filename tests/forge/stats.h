#pragma once
#include "settings.h"

namespace forge {
using Counts=std::array<int,5>;
inline double score(double elo) { return 1/(1+std::pow(10.,-elo/400)); }

// Constrained multinomial likelihood, omitting the common empirical term.
// The multiplier is inside the interval where every fitted mass is positive.
inline double fit(const Counts& counts,double mean) {
  double lo=-1/(1-mean),hi=1/mean,x=0;
  for (int it=0;it<64;++it) {
    double f=0,slope=0;
    for (int i=0;i<5;++i) {
      const double d=i*0.25-mean,w=counts[i] ? counts[i] : .001;
      const double r=d/(1+x*d);
      f+=w*r; slope+=w*r*r;
    }
    if (std::abs(f)<1e-10 || hi-lo<1e-14) break;
    (f>0 ? lo : hi)=x;
    const double step=x+f/slope;
    x=(lo<step && step<hi) ? step : (lo+hi)/2;
  }
  double result=0;
  for (int i=0;i<5;++i)
    result-=(counts[i] ? counts[i] : .001)*std::log1p(x*(i*0.25-mean));
  return result;
}
struct Test {
  double s0,s1,lower,upper;
  int cap;
  explicit Test(const Json& c) {
    s0=score(c.at("elo0").integer()); s1=score(c.at("elo1").integer());
    const double a=pos(c,"alpha_percent",49)/100.,b=pos(c,"beta_percent",49)/100.;
    require(s0>0 && s0<s1 && s1<1,"invalid Elo bounds");
    lower=std::log(b/(1-a)); upper=std::log((1-b)/a); cap=pos(c,"cap");
  }
  double llr(const Counts& bins) const { return fit(bins,s1)-fit(bins,s0); }
  int verdict(double z) const { return int(z>=upper)-int(z<=lower); }
};
inline void replay(const Test& test,std::istream& input) {
  int bin,n=0,decision=0;
  double z=0;
  Counts bins{};
  while (n<test.cap && !decision && input>>bin) {
    require(bin>=0 && bin<5,"invalid paired score");
    ++bins[bin]; ++n;
    z=test.llr(bins); decision=test.verdict(z);
  }
  require(n>0,"empty match");
  std::cout<<"{\"pairs\":"<<n<<",\"llr\":"<<z<<",\"decision\":"<<decision<<",\"bins\":";
  array_json(std::cout,bins.data(),5); std::cout<<"}\n";
}
inline void simulate(const Test& test,int elo,const Json& spec,Rng& rng) {
  const double draw=pos(spec,"draw_percent",99)/100.,win=score(elo)-draw/2;
  require(win>=0 && win+draw<=1,"invalid simulated score");
  const auto game=[&]() {
    const double u=double(rng.next()>>11)*0x1p-53;
    return u<win ? 2 : u<win+draw ? 1 : 0;
  };
  const int reps=pos(spec,"repeats"),fixed=pos(spec,"fixed_pairs");
  int h0=0,h1=0,fixed_positive=0,agree=0;
  long long total=0;
  for (int trial=0;trial<reps;++trial) {
    Counts bins{};
    int decision=0,net=0,n=0;
    for (int k=1;k<=fixed || (!decision && k<=test.cap);++k) {
      const int a=game(),b=game(),bin=a+b;
      if (k<=fixed) net+=bin-2;
      if (decision || k>test.cap) continue;
      ++bins[bin]; n=k; decision=test.verdict(test.llr(bins));
    }
    total+=n; h0+=decision<0; h1+=decision>0;
    fixed_positive+=net>0; agree+=decision && decision==((net>0)-(net<0));
  }
  std::cout<<"{\"elo\":"<<elo<<",\"mean\":"<<double(total)/reps<<",\"H0\":"<<h0<<",\"H1\":"<<h1
           <<",\"open\":"<<reps-h0-h1<<",\"fixed_positive\":"<<fixed_positive<<",\"agree\":"<<agree<<"}\n";
}
inline void simulations() {
  const auto& spec=cfg.j.at("simulation");
  Rng rng(pos(spec,"seed"));
  for (auto name:{"S","C"})
    for (const auto& elo:spec.at("elos").array)
      simulate(Test(cfg.j.at(name)),elo.integer(),spec,rng);
}
} // namespace forge
