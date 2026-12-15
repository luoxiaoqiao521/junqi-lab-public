#pragma once
#include "study.h"

namespace forge {
// Same five-bin paired likelihood, incremental H0/H1 boundaries and draw generator as forge.
// No game used to select a bundle is used in its test.
inline void power() {
  const auto& sim=cfg.j.at("simulation");
  const double draw=pos(sim,"draw_percent",99)/100.;
  Rng rng(param("sim_seed"));
  const auto paired=[&](double elo) {
    const double win=score(elo)-draw/2;
    const auto game=[&]() {
      const double u=double(rng.next()>>11)*0x1p-53;
      return u<win ? 2 : u<win+draw ? 1 : 0;
    };
    return game()+game();
  };
  const int n=param("sim_trials"),k=param("bundle_candidates"),pilot=param("selection_deals");
  for (int mode:{0,1,2}) for (int elo:{0,10,20,30}) {
    const Test test(cfg.j.at(mode ? "C" : "S"));
    const int stride=mode ? param("per_cycle") : 1;
    const int cap=mode ? stride*param("cycles") : pos(options(),"cap");
    int high=0,low=0,skip=0,used=0,chosen=0,eligible=0,miss=0;
    for (int trial=0;trial<n;++trial) {
      int count=0;
      if (mode==2) {
        for (int j=0;j<k;++j) {
          int net=0;
          for (int i=0;i<pilot;++i) net+=paired(double(elo)/k)-2;
          count+=net>0;
        }
        if (!count) { ++skip; continue; }
        chosen+=count;
      }
      const double truth=mode==2 ? double(elo)*count/k : elo;
      Counts bins{};
      int verdict=0;
      for (int i=1;i<=cap && !verdict;++i) {
        ++bins[paired(truth)];
        ++used;
        if (i%stride==0) verdict=test.verdict(test.llr(bins));
      }
      high+=verdict>0; low+=verdict<0;
      eligible+=truth>=cfg.j.at(mode ? "C" : "S").at("elo1").integer();
      miss+=(truth>=cfg.j.at(mode ? "C" : "S").at("elo1").integer() && verdict<0);
    }
    std::cout<<"{\"mode\":"<<mode<<",\"elo\":"<<elo<<",\"trials\":"<<n<<",\"H1\":"<<high
             <<",\"H0\":"<<low<<",\"open\":"<<n-high-low-skip<<",\"skip\":"<<skip<<",\"chosen\":"<<chosen
             <<",\"eligible\":"<<eligible<<",\"miss\":"<<miss<<",\"pairs\":"<<used<<"}\n";
  }
}
} // namespace forge
