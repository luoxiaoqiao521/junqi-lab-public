#include "panel.h"
#include "decision_audit.h"
#include <future>
#include <deque>

namespace hv {
// Reuse the internal calibration fold only. Compare matched roots from
// completed champion games, independent of the final family pool.
struct Probe {
  int chosen=0,changed=0,reproduced=0;
  uint64_t levels[9]{};
  double time[2]{},peak[2]{},history[2]{};
  int observed=0;
  DecisionAudit audit;
  void play(const Panel& panel,int index,const Policy& p,int stride,bool diagnostic) {
    const auto d=panel.deal(0,index);
    const auto& cfg=p.cfg;
    const auto vis=mode(p.dark);
    std::ifstream in("data/derived/hv1/train-"+std::to_string(index)+".bin",std::ios::binary);
    int result=0;
    in.read(reinterpret_cast<char*>(&result),sizeof(result));
    expect_value(bool(in) && result>0 && int(p.dark)==index%2,"wrong completed game");
    State s;
    init_state(s,d.ranks,d.first,cfg.rules);
    std::vector<Seat> streams;
    std::vector<History> base;
    for (int j=0;j<4;++j) {
      const auto v=observe(s,j,vis);
      streams.emplace_back(v,p.dark); base.emplace_back(v);
    }
    Move m;
    while (in.read(reinterpret_cast<char*>(&m),sizeof(m))) {
      const int seat=s.to_move;
      expect_value(s.result==Result::Ongoing && is_legal(s,m),"invalid recorded prefix");
      if (s.ply%stride==(index/2)%stride) {
        expect_value(same_observation(base[seat].view,streams[seat].history.view),"view mismatch");
        do1::Choice x[2];
        for (int k=0;k<2;++k) {
          const int side=(k+chosen+index/2)%2;
          const auto start=Clock::now();
          x[side]=side ? champion(base[seat],p.prior,cfg,p.dark) : streams[seat].choose(p);
          const double dt=ms(start);
          time[side]+=dt; peak[side]=std::max(peak[side],dt);
        }
        expect_value(x[1].move==m && is_legal(s,x[0].move) && x[0].depth>=1 && x[0].depth<=8,
                     "champion replay or candidate legality");
        ++reproduced;
        if (diagnostic) audit.assess(s,streams[seat],p,x[0].move,x[1].move);
        ++chosen; ++levels[x[0].depth]; changed+=!(x[0].move==m);
      }
      const auto e=step(s,m,cfg.rules);
      for (int j=0;j<4;++j) {
        const auto v=observe(s,j,vis);
        const auto start=Clock::now();
        streams[j].advance(v,m,e.outcome,p);
        history[0]+=ms(start);
        const auto tick=Clock::now();
        base[j].advance(v,m,e.outcome,cfg.rules);
        history[1]+=ms(tick);
      }
      ++observed;
    }
    expect_value(int(s.result)==result && in.eof(),"invalid recorded result");
  }
};

int run(int argc,char** argv) {
  const std::string stage=argc==8 ? argv[7] : "";
  expect_value(argc==7 || stage=="diagnostic" || stage=="serial",
               "mode variant scale weights games stride [diagnostic|serial]");
  const bool diagnostic=stage=="diagnostic";
  const Panel panel; panel.print();
  const int workers=stage=="serial" ? 1 : panel.params.at("workers").integer();
  const bool dark=std::stoi(argv[1])!=0;
  const auto b=panel.model(dark);
  const Forest forest(argv[4]);
  const Policy p{panel.cfg,b,forest,dark,argv[2],std::stoi(argv[3])*.01};
  const int n=std::stoi(argv[5]),stride=std::stoi(argv[6]);
  expect_value(n>0 && n<=1000 && stride>=1 && stride<80,"invalid probe");
  std::deque<std::future<Probe>> work;
  Probe all;
  auto finish=[&] {
    const auto x=work.front().get(); work.pop_front();
    all.audit.add(x.audit);
    all.chosen+=x.chosen; all.changed+=x.changed;
    all.observed+=x.observed; all.reproduced+=x.reproduced;
    for (int j=0;j<2;++j) {
      all.time[j]+=x.time[j];
      all.history[j]+=x.history[j];
      all.peak[j]=std::max(all.peak[j],x.peak[j]);
    }
    for (int i=1;i<=8;++i) all.levels[i]+=x.levels[i];
  };
  for (int i=8+int(dark);i<n;i+=10) {
    work.push_back(std::async(std::launch::async,[&,i] {
      Probe probe;
      probe.play(panel,i,p,stride,diagnostic);
      return probe;
    }));
    if (int(work.size())==workers) finish();
  }
  while (!work.empty()) finish();
  expect_value(all.chosen>0 && all.reproduced==all.chosen,"insufficient roots");
  std::cout<<"{\"event\":0,\"mode\":"<<int(dark)<<",\"workers\":"<<workers<<",\"matched\":"<<all.chosen
    <<",\"reproduced\":"<<all.reproduced<<",\"changed\":"<<all.changed<<",\"timing\":[";
  for (int j=0;j<2;++j) {
    const double cost=all.history[j]/all.observed;
    std::cout<<(j ? "," : "")<<"{\"amortized_ms\":"<<all.time[j]/all.chosen+cost
             <<",\"prefix_ms\":"<<cost<<",\"peak_ms\":"<<all.peak[j]<<"}";
  }
  std::cout<<"],\"depths\":[";
  for (int j=1;j<=8;++j) std::cout<<(j>1 ? "," : "")<<all.levels[j];
  std::cout<<"]";
  if (diagnostic) all.audit.print();
  std::cout<<"}"<<std::endl;
  return 0;
}
}
int main(int argc,char** argv) {
  try { return hv::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
