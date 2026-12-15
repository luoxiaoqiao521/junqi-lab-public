// Reuse the exact pilot table, B player and deal array without the pilot CLI cap.
#define main do1_pilot_main
#include "../probe.cpp"
#undef main

int main() {
  using namespace do1;
  try {
    const auto j=parse_json(read_text("tests/do1/plan.json"));
    const Settings cfg(j);
    const Panel panel(cfg,j);
    const BeliefPackage model{OpeningPrior(panel.counts,cfg.alpha)};
    fixtures(cfg,model);
    std::cout<<std::setprecision(15)<<"{\"isolation\":16,\"rules\":\""<<rules_hash(cfg.rules)
             <<"\",\"observation\":\""<<cfg.obs_hash<<"\",\"prior\":\""<<fnv1a(&panel.counts,sizeof(panel.counts))
             <<"\",\"budget\":"<<cfg.nodes<<"}"<<std::endl;
    int index,team;
    while (std::cin>>index>>team) {
      expect_value(index>=20 && index<200 && (team==0 || team==1),"not a continuation");
      game(index,team,panel.pilot.at(index),cfg,model);
    }
    return 0;
  } catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
