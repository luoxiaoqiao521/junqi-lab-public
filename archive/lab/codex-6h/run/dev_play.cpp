// Generate frozen four-dark HV3 records. Explicitly separate training from evaluation.
#include "../../tests/hv3/player.h"
#include "../../tests/hv2/record.h"
#include <atomic>
#include <future>

namespace hv3 {
Record game(const Panel& panel,const Hv3& player,int index,int split) {
  Record r{1,split,index,0,{}};
  const auto d=panel.deal(split,index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)),true);
  while (s.result==Result::Ongoing) {
    const auto x=player.choose(seats[s.to_move]);
    expect_value(is_legal(s,x.move),"invalid champion move");
    const auto e=step(s,x.move,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),e.move,e.outcome,player.fp.policy);
    r.moves.push_back(x.move);
  }
  r.result=int(s.result);
  return r;
}

int run(int argc,char** argv) {
  expect_value(argc==6 || (argc==7 && std::string(argv[6])=="train-joint"),"model dir begin end workers [train-joint]");
  const int split=argc==6 ? 1 : 0;
  expect_value((split==0)==(std::string(argv[2])=="j0"),"split and directory");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const Belief3 b(argv[1],0.);
  const Hv3 player{fp,b};
  const int start=std::stoi(argv[3]),end=std::stoi(argv[4]),workers=std::stoi(argv[5]);
  expect_value(start>=0 && start<end && workers>0 && workers<=32,"range");
  std::atomic<int> next{start};
  std::vector<std::promise<Record>> rows(size_t(end-start));
  std::vector<std::future<void>> jobs;
  for (int w=0;w<workers;++w) jobs.push_back(std::async(std::launch::async,[&]{
    for (;;) {
      const int i=next.fetch_add(1);
      if (i>=end) return;
      auto& output=rows[i-start];
      try { output.set_value(game(panel,player,i,split)); }
      catch (...) { output.set_exception(std::current_exception()); }
    }
  }));
  for (auto& row:rows) {
    const auto g=row.get_future().get();
    g.save(argv[2]);
    std::cout<<"{\"index\":"<<g.index<<",\"result\":"<<g.result<<",\"plies\":"<<g.moves.size()<<"}"<<std::endl;
  }
  for (auto& job:jobs) job.get();
  return 0;
}
} // namespace hv3
int main(int argc,char** argv) {
  try { return hv3::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
