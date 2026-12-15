// HV3 against frozen HV1 (tests/hv1/frozen.h), each deal played twice with teams swapped.
// Usage: arena check <dark> <model.bin> <cases>
//        arena play <split> <dark> <model.bin> <begin> <count> <workers>
#include "player.h"
#include "../hv1/frozen.h"
#include <deque>
#include <future>

namespace hv3 {
struct Side { double ms=0; long long nodes=0; int moves=0; };

struct Match {
  int pair=0,swap=0,result=0,plies=0,units=0,first_loss=-1;
  Side side[2];  // 0 HV3, 1 HV1
  void play(const Panel& panel,const Bundle& champion,const Hv3& hv3,int split,int index,int swapped) {
    pair=index; swap=swapped;
    const bool dark=hv3.fp.dark;
    const auto d=panel.deal(split,index);
    const auto& rules=panel.cfg.rules;
    State s;
    init_state(s,d.ranks,d.first,rules);
    std::vector<Seat> mine;
    std::vector<Player> theirs;
    mine.reserve(kSeats); theirs.reserve(kSeats);
    for (int j=0;j<kSeats;++j) {
      const auto v=observe(s,j,mode(dark));
      mine.emplace_back(v,dark); theirs.emplace_back(champion,v);
    }
    const auto ours=[&](int seat) { return team_of(seat)==swap; };
    while (s.result==Result::Ongoing) {
      const int actor=s.to_move,k=ours(actor) ? 0 : 1;
      const auto start=Clock::now();
      const auto x=k==0 ? hv3.choose(mine[actor]) : theirs[actor].choose();
      side[k].ms+=ms(start); side[k].nodes+=x.nodes; ++side[k].moves;
      expect_value(is_legal(s,x.move),"illegal match move");
      const auto e=step(s,x.move,rules);
      for (int j=0;j<kSeats;++j) {
        const auto v=observe(s,j,mode(dark));
        if (ours(j)) mine[j].advance(v,e.move,e.outcome,hv3.fp.policy);
        else theirs[j].advance(v,e.move,e.outcome);
        if (e.exit_reason[j]==ExitReason::FlagRemoved && first_loss<0) first_loss=ours(j) ? 0 : 1;
      }
    }
    plies=s.ply; result=int(s.result);
    const bool decided=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
    units=!decided ? 1 : 2*int((s.result==Result::Team0Wins)==(swap==0));
  }
  void print() const {
    std::cout<<"{\"pair\":"<<pair<<",\"swap\":"<<swap<<",\"result\":"<<result<<",\"plies\":"<<plies
      <<",\"units\":"<<units<<",\"first_loss\":"<<first_loss;
    for (int k=0;k<2;++k) std::cout<<",\""<<(k ? "hv1" : "hv3")<<"\":["<<side[k].moves<<','<<side[k].ms<<','<<side[k].nodes<<']';
    std::cout<<"}"<<std::endl;
  }
};

int check(const Panel& panel,char** argv) {
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  const Belief3 belief(argv[3],0.);
  const int cases=std::stoi(argv[4]);
  const int contacts=isolation(Hv3{fp,belief},panel.params.at("isolation").integer()+7,cases);
  std::cout<<"{\"dark\":"<<dark<<",\"isolation_cases\":"<<cases<<",\"collision_prefixes\":"<<contacts<<"}"<<std::endl;
  return 0;
}

int play(const Panel& panel,char** argv) {
  const int split=std::stoi(argv[2]);
  const bool dark=std::stoi(argv[3])!=0;
  const FrozenParts fp(panel,dark);
  const Bundle champion(dark);
  const Belief3 belief(argv[4],0.);
  const Hv3 hv3{fp,belief};
  const int begin=std::stoi(argv[5]),count=std::stoi(argv[6]),workers=std::stoi(argv[7]);
  expect_value(split>=0 && split<3 && begin>=0 && count>0 && workers>0 && workers<=32,"range");
  std::deque<std::future<Match>> active;
  int next=0;
  while (true) {
    while (int(active.size())<workers && next<2*count)
      active.push_back(std::async(std::launch::async,[&,g=next++] {
        Match m; m.play(panel,champion,hv3,split,begin+g/2,g%2); return m;
      }));
    if (active.empty()) break;
    active.front().get().print();
    active.pop_front();
  }
  return 0;
}

int run(int argc,char** argv) {
  expect_value(argc>=2,"see usage");
  const std::string stage=argv[1];
  const Panel panel;
  if (stage=="check" && argc==5) return check(panel,argv);
  expect_value(stage=="play" && argc==8,"check dark model cases | play split dark model begin count workers");
  return play(panel,argv);
}
} // namespace hv3

int main(int argc,char** argv) {
  try { return hv3::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
