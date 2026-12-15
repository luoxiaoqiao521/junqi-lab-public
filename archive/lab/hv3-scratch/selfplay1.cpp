// Scratch: frozen HV1 against itself on development-split deals (held-out probe data). Writes finished games only.
// Usage: selfplay <dir> <dark 0|1> <begin> <end> <workers>
#include "record.h"
#include "../../tests/hv1/frozen.h"
#include <deque>
#include <future>

namespace hv2 {
struct Game {
  Record r;
  double time=0;
  int moves=0;
  void play(const Panel& panel,const Bundle& bundle,bool dark,int index) {
    r.dark=dark; r.split=1; r.index=index;
    const auto d=panel.deal(1,index);
    const auto& rules=panel.cfg.rules;
    State s;
    init_state(s,d.ranks,d.first,rules);
    std::vector<Player> seats;
    seats.reserve(kSeats);
    for (int j=0;j<kSeats;++j) seats.emplace_back(bundle,observe(s,j,mode(dark)));
    while (s.result==Result::Ongoing) {
      const auto start=Clock::now();
      const auto x=seats[s.to_move].choose();
      time+=ms(start); ++moves;
      expect_value(is_legal(s,x.move),"illegal self-play move");
      const auto e=step(s,x.move,rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(dark)),e.move,e.outcome);
      r.moves.push_back(x.move);
    }
    r.result=int(s.result);
  }
};

int run(int argc,char** argv) {
  expect_value(argc==6,"dir dark begin end workers");
  const std::string dir=argv[1];
  const bool dark=std::stoi(argv[2])!=0;
  const int begin=std::stoi(argv[3]),end=std::stoi(argv[4]),workers=std::stoi(argv[5]);
  expect_value(begin>=0 && begin<end && workers>=1 && workers<=32,"range");
  const Panel panel;
  const Bundle bundle(dark);
  std::deque<std::future<Game>> active;
  int next=begin;
  while (true) {
    while (int(active.size())<workers && next<end)
      active.push_back(std::async(std::launch::async,[&,i=next++] { Game g; g.play(panel,bundle,dark,i); return g; }));
    if (active.empty()) break;
    const auto g=active.front().get();
    active.pop_front();
    g.r.save(dir);
    std::cout<<"{\"index\":"<<g.r.index<<",\"dark\":"<<g.r.dark<<",\"result\":"<<g.r.result
             <<",\"plies\":"<<g.r.moves.size()<<",\"ms_per_move\":"<<g.time/g.moves<<"}"<<std::endl;
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
