// Diagnosis: plain HV1 (via HV2 at k=0) against an HV1 whose beliefs ignore behaviour evidence
// about our team (its refine still reads its own partner). Measures the concealment ceiling.
// Usage: blind_arena <split> <dark> <model> <begin> <count> <workers>
#include "player.h"
#include <deque>
#include <future>

namespace hv2 {
struct Game {
  int pair=0,swap=0,units=0;
  void play(const Panel& panel,const Hv2& us,const Hv2& them,int split,int index,int swapped) {
    pair=index; swap=swapped;
    const bool dark=us.fp.dark;
    const auto d=panel.deal(split,index);
    State s;
    init_state(s,d.ranks,d.first,panel.cfg.rules);
    std::vector<Seat> seats;
    seats.reserve(kSeats);
    for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(dark)),dark);
    while (s.result==Result::Ongoing) {
      const int a=s.to_move;
      const auto x=team_of(a)==swap ? us.choose(seats[a]) : them.choose(seats[a]);
      const auto e=step(s,x.move,panel.cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(dark)),e.move,e.outcome,us.fp.policy);
    }
    const bool decided=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
    units=!decided ? 1 : 2*int((s.result==Result::Team0Wins)==(swap==0));
  }
};

int run(int argc,char** argv) {
  expect_value(argc==7,"split dark model begin count workers");
  const Panel panel;
  const int split=std::stoi(argv[1]);
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  const Value zero(argv[3],0);
  const Hv2 us{fp,zero},them{fp,zero,true};
  const int begin=std::stoi(argv[4]),count=std::stoi(argv[5]),workers=std::stoi(argv[6]);
  std::deque<std::future<Game>> active;
  int next=0;
  while (true) {
    while (int(active.size())<workers && next<2*count)
      active.push_back(std::async(std::launch::async,[&,g=next++] { Game m; m.play(panel,us,them,split,begin+g/2,g%2); return m; }));
    if (active.empty()) break;
    const auto m=active.front().get();
    active.pop_front();
    std::cout<<"{\"pair\":"<<m.pair<<",\"swap\":"<<m.swap<<",\"units\":"<<m.units<<"}"<<std::endl;
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
