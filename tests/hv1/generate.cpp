// A training record contains only the public moves of a COMPLETED engine game.
// Referee-side reconstruction for training is in a separate executable.
#include "panel.h"
#include "player.h"
#include <future>
#include <deque>

namespace hv {
struct Teachers {
  std::string name[2];
  double scale[2];
  Forest weights;
};

struct Finished {
  int game=0,result=0,retries=0;
  double time=0,peak=0;
  std::vector<Move> moves;
  void play(const Panel& panel,int i,const Teachers& t) {
    game=i;
    const bool dark=bool(i%2);
    const auto& cfg=panel.cfg;
    const auto d=panel.deal(0,i);
    const auto model=panel.model(dark);
    State s;
    init_state(s,d.ranks,d.first,cfg.rules);
    const Policy players[2]={{cfg,model,t.weights,dark,t.name[0],t.scale[0]},
                             {cfg,model,t.weights,dark,t.name[1],t.scale[1]}};
    const auto policy=[&](int seat)->const Policy& { return players[team_of(seat)^((i/2)%2)]; };
    std::vector<Seat> streams;
    streams.reserve(kSeats);
    for (int j=0;j<4;++j) streams.emplace_back(observe(s,j,mode(dark)),dark);
    while (s.result==Result::Ongoing) {
      const auto start=Clock::now();
      const auto& p=policy(s.to_move);
      do1::Choice x;
      try { x=streams[s.to_move].choose(p); }
      catch (const std::runtime_error& error) {
        if (p.variant!="champ" || std::string(error.what())!="no supported move") throw;
        auto one=cfg;
        one.depth=1; ++retries;
        x=champion(streams[s.to_move].history,model,one,dark);
      }
      const double dt=ms(start);
      time+=dt; peak=std::max(peak,dt);
      expect_value(x.depth>=1 && x.nodes<=cfg.nodes && is_legal(s,x.move),"training move");
      const auto e=step(s,x.move,cfg.rules);
      for (int j=0;j<kSeats;++j)
        streams[j].advance(observe(s,j,mode(dark)),e.move,e.outcome,policy(j));
      moves.push_back(x.move);
    }
    result=int(s.result);
  }
  void save() const {
    std::string path="data/derived/hv1/train-"+std::to_string(game)+".bin";
    expect_value(!std::filesystem::exists(path) && result>0,"completed games only, no overwrite");
    std::ofstream out(path,std::ios::binary);
    out.write(reinterpret_cast<const char*>(&result),sizeof(result));
    out.write(reinterpret_cast<const char*>(moves.data()),std::streamsize(moves.size()*sizeof(Move)));
    out.close();
    expect_value(bool(out),"training stream");
    std::cout<<"{\"event\":"<<game<<",\"dark\":"<<game%2<<",\"result\":"<<result
             <<",\"retries\":"<<retries<<",\"plies\":"<<moves.size()<<",\"ms\":"<<time<<",\"peak\":"<<peak<<"}"<<std::endl;
  }
};

int run(int argc,char** argv) {
  const Panel panel;
  panel.print();
  if (argc==1) return 0;
  expect_value(argc==3 || argc==8,"begin end [first scale second scale weights]");
  const Teachers t=argc==3 ? Teachers{{"champ","champ"},{0,0},Forest("none")} :
    Teachers{{argv[3],argv[5]},{.01*std::stoi(argv[4]),.01*std::stoi(argv[6])},Forest(argv[7])};
  const int first=std::stoi(argv[1]),end=std::stoi(argv[2]);
  const int count=panel.params.at("workers").integer(),limit=panel.params.at("block_seconds").integer();
  expect_value(first>=0 && first<end && count>=1 && count<=12 && limit>0 && limit<1000,"block");
  const auto start=Clock::now();
  std::deque<std::future<Finished>> active;
  int next=first;
  while (true) {
    while (int(active.size())<count && next<end && ms(start)<1000.*limit) {
      active.push_back(std::async(std::launch::async,[&,i=next++] {
        Finished g; g.play(panel,i,t); return g;
      }));
    }
    if (active.empty()) break;
    active.front().get().save(); active.pop_front();
  }
  return 0;
}
}
int main(int argc,char** argv) {
  try { return hv::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
