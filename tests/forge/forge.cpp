#include "stats.h"
#include "calibration.h"
#include "policy_fit.h"
#include "flag_loss.h"
#include "outcome_fit.h"
#include "divergence.h"
#include "fifth.h"

namespace forge {
void policy_fixture(const State& s) {
  std::vector<Move> legal;
  legal_moves(s,legal);
  Features weights{};
  weights[3]=-1;  // Put all captures after the quiet moves to test their protection.
  const Policy fixture(weights);
  require(fixture.narrow(s,legal,move_dist(),2).empty(),"policy reduced a shallow node");
  const auto reduce=fixture.narrow(s,legal,move_dist(),fixture.minimum);
  int quiet=0;
  for (size_t i=0;i<reduce.size();++i) {
    const bool expected=s.seat_at[legal[i].to]<0 && ++quiet>fixture.top;
    require(bool(reduce[i])==expected,"policy reduced a protected move");
  }
  require(quiet>fixture.top,"policy fixture did not reduce a quiet move");
}
void variant_fixtures(State start) {
  policy_fixture(visible(full_view(start)));
  const int team=team_of(start.to_move);
  V5 clock(cfg.rules,cfg.nodes,G8);
  start.no_progress=cfg.rules.no_progress_limit-1;
  const auto seen=visible(full_view(start));
  const auto raw=evaluate(seen,team,true);
  const auto scaled=clock.leaf(seen,team);
  require(seen.no_progress==start.no_progress && clock.triggers==1 &&
          std::abs(scaled)<=std::abs(raw) && raw*scaled>=0,"clock did not discount");
  start.no_progress=0;
  require(clock.leaf(start,team)==evaluate(start,team,true),"clock after collision");
  for (const auto name:{"Guard","Bomb","Rail","Guard+Bomb+Rail","D1","D2","G7","v51","v52","v51pack","v52pack",
                        "G9","G1","step","captures","leaf","G2","G3","G4","G5","G6","G8"}) {
    bool refused=false;
    try { Player{name}.choose(observe(start,start.to_move),cfg.rules,{cfg.nodes}); }
    catch (const std::runtime_error&) { refused=true; }
    require(refused,"candidate accepted hidden board");
  }
  V5 exchange(cfg.rules,cfg.nodes,G2|G6);
  const Move take{0,1};
  start.rank_at[0]=Bomb; start.rank_at[1]=Mine;
  require(exchange.gain(start,take)==cfg.value[Mine]-cfg.value[Bomb],"bomb exchange");
  start.rank_at[0]=Engineer;
  require(exchange.gain(start,take)==cfg.value[Mine],"engineer clearance");
  start.rank_at[0]=Marshal;
  require(exchange.gain(start,take)==-cfg.value[Marshal],"failed clearance");
}
void fixtures() {
  const State start=Deal(pos(cfg.j,"first_replay")).start;
  variant_fixtures(start);
  Player engine{"v5rt"};
  bool rejected=false;
  try { engine.choose(observe(start,start.to_move),cfg.rules,{cfg.nodes}); }
  catch (const std::runtime_error&) { rejected=true; }
  require(rejected,"dark observation accepted");
  const auto view=full_view(start);
  const auto a=engine.choose(view,cfg.rules,{cfg.nodes});
  auto saved=engine.last;
  const auto b=engine.choose(view,cfg.rules,{cfg.nodes});
  require(a==b && saved.value==engine.last.value && saved.depth==engine.last.depth,"warm table changed decision");
  require(std::string(evidence(Bomb,Flag))=="pending_R4" &&
          std::string(evidence(Bomb,Mine))=="pending_R5","pending tags lost");
  const std::vector<double> maxima{0,5,3,5,-4,3,5,-1};
  require(earliest(maxima,1,0,4,2)==1 && earliest(maxima,1,0,4,6)==-1,"nonmonotone attribution");
  std::cout<<"{\"ok\":true}\n";
}
}

int main(int argc,char** argv) try {
  using namespace forge;
  require(argc>=3,"usage: forge CONFIG MODE ...");
  cfg.load(argv[1]);
  std::cout<<std::setprecision(17);
  const std::string mode=argv[2];
  const Test screen(cfg.j.at("S")),confirm(cfg.j.at("C"));
  if (mode=="simulate") simulations();
  else if (mode=="fixtures") fixtures();
  else if (mode=="screen5" || mode=="bundle5") fifth_test(std::cin,mode=="bundle5");
  else if (mode=="puzzles" && argc>3) puzzle_trial(std::cin,argc-3,argv+3);
  else if (mode=="split" && argc==6) divergence(std::stoi(argv[3]),argv[4],std::stoi(argv[5]));
  else if (mode=="flags" || mode=="save") flag_losses(std::cin,mode=="save");
  else if (mode=="self" && argc==5) self_game(std::stoi(argv[3]),std::stoi(argv[4]));
  else if (mode=="fit-outcome") fit_outcome(std::cin);
  else if (mode=="exposure") exposure(std::cin);
  else if (mode=="fit-policy") fit_policy(std::cin);
  else if (mode=="calibrate") calibrate(std::cin);
  else if (mode=="bank") rebuild_bank(std::cin);
  else if (mode=="judge" && argc==5) diagnose(std::stoi(argv[3]),std::stoi(argv[4]),std::cin);
  else if (mode=="bench" && argc==6) benchmark(argv[3],std::stoi(argv[4]),std::stoi(argv[5]),std::cin);
  else if (mode=="rollout" && argc==7)
    rollout(std::stoi(argv[3]),std::stoi(argv[4]),argv[5],std::stoi(argv[6]),std::cin);
  else if (mode=="play" && argc==9) {
    Match match(argv[5],argv[6],std::stoi(argv[4]),std::stoi(argv[7]),std::stoi(argv[8]));
    play(std::stoi(argv[3]),match);
  }
  else if (mode=="pair" && argc==8) {
    for (int team=0;team<2;++team) {
      Match match(argv[4],argv[5],team,std::stoi(argv[6]),std::stoi(argv[7]));
      play(std::stoi(argv[3]),match);
    }
  }
  else if (mode=="S" || mode=="C") replay(mode=="S" ? screen : confirm,std::cin);
  else if (mode=="check") std::cout<<"{\"ok\":true}\n";
  else throw std::runtime_error("invalid command");
  return 0;
} catch (const std::exception& e) {
  std::cerr<<"forge: "<<e.what()<<'\n'; return 1;
}
