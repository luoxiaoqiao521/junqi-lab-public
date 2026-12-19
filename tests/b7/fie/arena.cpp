// Referee only. Aggregate outcomes, timings and work, no rank answers or move lists.
#include "arena_checks.h"

namespace b7 {
struct Played {
  int result=0,units=0,plies=0,first_out=-1,first_ply=-1;
  Side a,b;
  double path_ms=0;
  void emit(int split,int id,int swap,bool anchor) const {
    std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<id<<",\"swap\":"<<swap
      <<",\"opponent\":\""<<(anchor ? "hv1" : "hv3")<<"\",\"result\":"<<result<<",\"units\":"<<units
      <<",\"plies\":"<<plies<<",\"first_out_a\":"<<first_out<<",\"first_out_ply\":"<<first_ply
      <<",\"fallbacks\":0,\"trace_ms\":"<<path_ms<<",\"a\":";
    a.emit(); std::cout<<",\"b\":"; b.emit(); std::cout<<"}\n";
  }
};

struct Match {
  const Panel& panel;
  const Candidate& a;
  const hv3::Hv3& b;
  const hv::Bundle& hv1;
  int split;
  bool anchor;
  Played play(int index,int swap) const {
    const auto d=panel.deal(split,index);
    const auto& rules=panel.cfg.rules;
    State s;
    init_state(s,d.ranks,d.first,rules);
    std::vector<View> seats;
    std::vector<hv::Player> original;
    seats.reserve(4); original.reserve(4);
    const auto ours=[&](int actor) {return team_of(actor)==swap;};
    for (int v=0;v<kSeats;++v) {
      const auto o=observe(s,v,mode(true));
      seats.emplace_back(o);
      if (anchor) original.emplace_back(hv1,o);
    }
    Played g;
    while (s.result==Result::Ongoing) {
      const int v=s.to_move;
      const auto m=ours(v) ? g.a.play([&]{return a.choose(seats[v]);}) :
        g.b.play([&]{return anchor ? original[v].choose() : b.choose(seats[v]);});
      expect_value(is_legal(s,m),"illegal match move");
      const auto e=step(s,m,rules);
      for (int j=0;j<kSeats;++j) {
        const auto o=observe(s,j,mode(true));
        if (ours(j)) {
          seats[j].Seat::advance(o,m,e.outcome,a.fp.policy);
          const auto t=Clock::now();
          seats[j].path.advance(o,m,e.outcome);
          g.path_ms+=hv::ms(t);
        } else if (anchor) original[j].advance(o,m,e.outcome);
        else seats[j].Seat::advance(o,m,e.outcome,b.fp.policy);
        if (g.first_ply<0 && (e.eliminated_mask & (1<<j))) {
          g.first_ply=s.ply;
          g.first_out=int(ours(j));
        }
      }
    }
    g.result=int(s.result); g.plies=s.ply;
    const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
    g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
    expect_value(g.a.moves+g.b.moves==g.plies && g.result>0 && !fallbacks,"incomplete game");
    return g;
  }
};

inline bool registered(int split,int start,int pairs,bool anchor) {
  if (anchor) return split==1 && start==8500 && pairs==150;
  if (split==2) return start==5000 && pairs==450;
  if (split!=1) return false;
  if (pairs==32) return start==16800 || start==16832;
  if (pairs!=150) return false;
  for (int i:{7000,7150,7300,7500,7650,7800}) if (i==start) return true;
  return false;
}

inline void play(const Panel& panel,const Candidate& a,const hv3::Hv3& b,const hv::Bundle& hv1,char** argv) {
  const int split=std::stoi(argv[4]),start=std::stoi(argv[5]),pairs=std::stoi(argv[6]);
  const std::string side=argv[7];
  const bool anchor=side=="hv1";
  expect_value((anchor || side=="hv3") && registered(split,start,pairs,anchor),"unregistered comparison");
  const Match match{panel,a,b,hv1,split,anchor};
  const auto rows=parallel<Played>(2*pairs,[&](int i){return match.play(start+i/2,i%2);});
  int i=0;
  for (const auto& row:rows) {
    row.emit(split,start+i/2,i%2,anchor);
    ++i;
  }
}

int entry(int argc,char** argv) {
#ifndef B7_OBSERVE_CATCH
  throw std::runtime_error("require instrumented HV3 build");
#endif
  expect_value(argc>=4,"stage model net [reference or split start pairs opponent]");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const auto& opt=fp.policy.options;
  expect_value(fp.policy.variant=="long_dark" && opt.cap==1930 && opt.depth==8 && opt.width==2 &&
               opt.roots==18 && panel.cfg.nodes==65536 && fp.policy.shrink==1.1,"profile mismatch");
  const hv::Bundle hv1(true);
  const Belief3 champ(argv[2],0.);
  const Native net(argv[3]);
  const Candidate a{fp,champ,net};
  const hv3::Hv3 b{fp,champ};
  const std::string stage=argv[1];
  if (stage=="parity" && argc==5) parity(panel,a,argv[4]);
  else if (stage=="activation" && argc==4) activation(panel,a,b);
  else if (stage=="play" && argc==8) play(panel,a,b,hv1,argv);
  else throw std::runtime_error("unknown native stage or arguments");
  return 0;
}
} // namespace b7

int main(int argc,char** argv) {
  try { return b7::entry(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
