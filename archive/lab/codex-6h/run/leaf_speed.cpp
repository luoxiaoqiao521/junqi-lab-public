// Fixed g1 replays. Observe all opening, middle and late search leaves, returning
// the original hand score so every build times the same data. No dump or fitting.
#include "leafnet.h"
#include "record.h"
#include <future>
#include <cmath>

namespace hv2 {
struct Stats { long long n=0, roots=0; double us=0., sink=0.; };
struct Timer final : LeafHook {
  Stats& stats;
  LeafNetHook net;
  Timer(Stats& st,const LeafModel& m,const Position& p,const History& h,const Activity& a,int seat)
    : stats(st),net(m,p,h,a,seat) {}
  double leaf(const Position& p,double hand) override {
    const auto t=Clock::now();
    const double y=net.leaf(p,hand);
    stats.us+=hv::ms(t)*1000.;
    stats.sink+=y; ++stats.n;
    return hand;
  }
};

Stats replay(const Panel& panel,const FrozenParts& fp,const LeafModel& m,int i) {
  const auto r=Record::load(Record::path("g1",1,i));
  expect_value(r.split==0 && r.dark==1 && r.index==i,"training record");
  const auto d=panel.deal(r.split,i);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)),true);
  Stats st;
  const size_t len=r.moves.size();
  for (size_t t=0;t<=len*3/4 && t<len;++t) {
    if (!t || t==len/3 || t==len*3/4) {
      const int v=s.to_move;
      const auto& h=seats[v].history;
      const auto& trace=seats[v].trace;
      auto p=fp.root(h,trace);
      hv3_belief()->apply(p,h,trace,do2::predict(h,fp.prior),true);
      Timer meter(st,m,p,h,trace,v);
      Search search{fp.policy.cfg,fp.policy.options,v,team_of(v),true};
      search.leaf=&meter;
      search.choose(p);
      ++st.roots;
    }
    const auto e=step(s,r.moves.at(t),panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),e.move,e.outcome,fp.policy);
  }
  expect_value(st.n && std::isfinite(st.sink) && st.sink!=0,"empty timing or invalid score");
  return st;
}

int run(int argc,char** argv) {
  expect_value(argc==2 && hv3_belief(),"need model and HV3_MODEL");
  const LeafModel m(argv[1]);
  const Panel panel;
  const FrozenParts fp(panel,true);
  std::vector<std::future<Stats>> work;
  for (int i=2000;i<2032;++i) work.push_back(std::async(std::launch::async,[&,i]{return replay(panel,fp,m,i);}));
  Stats total;
  std::vector<Stats> results;
  for (auto& w:work) {
    auto x=w.get();
    total.us+=x.us; total.n+=x.n; total.roots+=x.roots; total.sink+=x.sink;
    results.push_back(x);
  }
  const double mean=total.us/total.n;
  double ss=0;
  for (auto& x:results) ss+=std::pow((x.us-x.n*mean)*32./total.n,2);
  const double sd=std::sqrt(ss/31.);
  std::cout<<std::setprecision(10)<<"{\"games\":32,\"decisions\":"<<total.roots<<",\"leaves\":"<<total.n
    <<",\"us\":"<<mean<<",\"sd\":"<<sd<<",\"se\":"<<sd/std::sqrt(32.)<<",\"checksum\":"<<total.sink
    <<",\"shape\":["<<m.seeds<<","<<m.h1<<","<<m.h2<<"]}"<<std::endl;
  return 0;
}
} // namespace hv2
int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
