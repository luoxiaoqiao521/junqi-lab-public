// Mirror match: two configurable HV3-style players (both use HV1 search code). Side A may use a larger
// search budget. Usage: mirror_arena <split> <dark> <model.bin|none> <begin> <count> <workers> <capA> <depthA> <widthA>
#include "player.h"
#include <deque>
#include <future>

namespace hv2 {
struct Game {
  int pair=0,swap=0,units=0;
  double ms[2]{};
  int moves[2]{};
  void play(const Panel& panel,const Hv2& a,const Hv2& b,int split,int index,int swapped) {
    pair=index; swap=swapped;
    const bool dark=a.fp.dark;
    const auto d=panel.deal(split,index);
    State s;
    init_state(s,d.ranks,d.first,panel.cfg.rules);
    std::vector<Seat> seats;
    seats.reserve(kSeats);
    for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(dark)),dark);
    while (s.result==Result::Ongoing) {
      const int who=s.to_move,k=team_of(who)==swap ? 0 : 1;
      const auto start=Clock::now();
      const auto x=k==0 ? a.choose(seats[who]) : b.choose(seats[who]);
      ms[k]+=hv::ms(start); ++moves[k];
      const auto e=step(s,x.move,panel.cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(dark)),e.move,e.outcome,a.fp.policy);
    }
    const bool decided=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
    units=!decided ? 1 : 2*int((s.result==Result::Team0Wins)==(swap==0));
  }
};

int run(int argc,char** argv) {
  expect_value(argc==10,"split dark model begin count workers capA depthA widthA");
  const Panel panel;
  const int split=std::stoi(argv[1]);
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  const Value zero("v1-"+std::to_string(int(dark))+"-gbdt",0);
  std::unique_ptr<Belief3> belief;
  if (std::string(argv[3])!="none") belief=std::make_unique<Belief3>(argv[3],0.);
  Options big=fp.policy.options;
  big.cap=std::stoi(argv[7]); big.depth=std::stoi(argv[8]); big.width=std::stoi(argv[9]);
  Hv2 a{fp,zero},b{fp,zero};
  a.b3=b.b3=belief.get();
  a.opt=&big; b.opt=&fp.policy.options;
  const int begin=std::stoi(argv[4]),count=std::stoi(argv[5]),workers=std::stoi(argv[6]);
  std::deque<std::future<Game>> active;
  int next=0;
  while (true) {
    while (int(active.size())<workers && next<2*count)
      active.push_back(std::async(std::launch::async,[&,g=next++] { Game m; m.play(panel,a,b,split,begin+g/2,g%2); return m; }));
    if (active.empty()) break;
    const auto m=active.front().get();
    active.pop_front();
    std::cout<<"{\"pair\":"<<m.pair<<",\"swap\":"<<m.swap<<",\"units\":"<<m.units<<",\"a\":["<<m.moves[0]<<','<<m.ms[0]
             <<"],\"b\":["<<m.moves[1]<<','<<m.ms[1]<<"]}"<<std::endl;
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
