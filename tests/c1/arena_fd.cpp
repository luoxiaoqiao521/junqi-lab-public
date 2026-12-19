// C1 four-dark arena: HV5 with only the HV2 leaf-term model swapped (A) against HV5 itself (B), or against
// HV3 for the anchor. Built with HV5's exact profile (tests/c1/build.py b7: cap 1496, AVX2, fp:precise).
// Referee only; aggregate rows (result, units, ms/nodes/moves per side), no layouts or move lists.
// Usage: arena_fd check <model> <k_centi>
//        arena_fd play <split> <start> <pairs> <model> <k_centi> <hv5|hv3>
#include "native_model.h"
#include "../hv2/search.h"

namespace b7 {
struct TermPlayer : Candidate {
  hv::Options options;
  hv2::Value term;
  TermPlayer(const FrozenParts& p,const Belief3& c,const Native& n,const std::string& model,int k_centi)
    : Candidate{p,c,n},options(p.policy.options),term(model,.01*k_centi) {
    expect_value(p.dark && options.cap==1930 && options.depth==8 && options.width==2 &&
                 options.roots==18 && p.policy.cfg.nodes==65536,"full search profile");
    static_assert(B7_SEARCH_CAP==1496,"HV5 cap");
    options.cap=B7_SEARCH_CAP;
    expect_value((term.type==1 || term.type==2) && k_centi>0,"leaf term");
  }
  do1::Choice choose(const View& v) const {
    Position p;
    root(v,p);
    const int s=v.history.view.viewer;
    expect_value(s==v.history.view.turn,"personal decision required");
    hv2::Search search{fp.policy.cfg,options,s,team_of(s),true,&term};
    return search.choose(p);
  }
};
} // namespace b7

// Reuse B7's isolation, visible-control, replay and timing helpers with the player type bound here.
#define Candidate TermPlayer
#include "arena_checks.h"
#undef Candidate

namespace c1 {
using namespace b7;

struct Game {
  int pair=0,swap=0,units=0,plies=0;
  Side a,b;
};

template<class B> Game play_one(const Panel& panel,const TermPlayer& a,const B& b,int split,int index,int swap) {
  Game g;
  g.pair=index; g.swap=swap;
  const auto d=panel.deal(split,index);
  const auto& rules=panel.cfg.rules;
  State s;
  init_state(s,d.ranks,d.first,rules);
  std::vector<View> seats;
  seats.reserve(4);
  for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
  while (s.result==Result::Ongoing) {
    const int v=s.to_move;
    const bool ours=team_of(v)==swap;
    const auto m=ours ? g.a.play([&]{return a.choose(seats[v]);}) : g.b.play([&]{return b.choose(seats[v]);});
    expect_value(is_legal(s,m),"illegal match move");
    const auto e=step(s,m,rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
  }
  g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  expect_value(g.a.moves+g.b.moves==g.plies && !fallbacks,"incomplete game");
  return g;
}

// Allocated ranges only (ops/deals.json, C1): screen split 1 12000-12449 in 150-pair waves, confirm split 2
// 6000-6449 (450 pairs), anchor vs HV3 from the anchor pool block 14500-14649.
inline bool registered(int split,int start,int pairs,const std::string& opp) {
  if (opp=="hv3") return split==1 && start==14500 && pairs==150;
  if (opp!="hv5") return false;
  if (split==2) return start==6000 && pairs==450;
  return split==1 && pairs==150 && (start==12000 || start==12150 || start==12300);
}

int run(int argc,char** argv) {
  expect_value(argc>=4,"check model k | play split start pairs model k opponent");
  const std::string stage=argv[1];
  const Panel panel;
  const FrozenParts fp(panel,true);
  const Belief3 champ("data/derived/hv3/b3-1.bin",0.);
  const Native net("D:/junqi-lab/build/b7/runs/mixadj/net.bin");
  const TermPlayer hv5{fp,champ,net,"v1-1-gbdt",3022};
  expect_value(hv5.term.fingerprint==4661974933284045632ull,"not the HV5 leaf term");
  if (stage=="check" && argc==4) {
    const TermPlayer a{fp,champ,net,argv[2],std::stoi(argv[3])};
    const auto sw=parallel<int>(48,[&](int i){return swapped(panel,a,i);});
    const auto vis=parallel<int>(32,[&](int i){return visible(panel,a,i);});
    // Move-change rate vs HV5 on 64 dev replays (h5, split 1 2400-2463) x 4 decision points.
    const auto ch=parallel<std::array<int,2>>(64,[&](int i) {
      Replay g(panel,fp.policy,2400+i);
      std::array<int,2> c{};
      for (int k=0;k<4;++k) {
        const auto& v=g.seek((2*k+1)*int(g.tape.moves.size())/8);
        const auto x=a.choose(v),y=hv5.choose(v);
        expect_value(is_legal(g.state,x.move) && is_legal(g.state,y.move),"check legality");
        c[0]+=!(x.move==y.move); c[1]+=1;
      }
      return c;
    });
    int changed=0,total=0,games=0;
    for (const auto& c:ch) { changed+=c[0]; total+=c[1]; games+=c[0]>0; }
    const int hits=std::accumulate(sw.begin(),sw.end(),0),control=std::accumulate(vis.begin(),vis.end(),0);
    expect_value(hits>0 && control>0,"isolation controls");
    std::cout<<"{\"model_fnv\":\""<<a.term.fingerprint<<"\",\"k\":"<<a.term.k<<",\"type\":"<<a.term.type
      <<",\"cap\":"<<a.options.cap<<",\"isolation\":48,\"contacts\":"<<hits<<",\"visible\":32,\"visible_changed\":"<<control
      <<",\"changed\":"<<changed<<",\"decisions\":"<<total<<",\"games_changed\":"<<games<<",\"fallbacks\":"<<fallbacks<<"}"<<std::endl;
    return 0;
  }
  expect_value(stage=="play" && argc==8,"play split start pairs model k opponent");
  const int split=std::stoi(argv[2]),start=std::stoi(argv[3]),pairs=std::stoi(argv[4]);
  const std::string opp=argv[7];
  expect_value(registered(split,start,pairs,opp),"unregistered comparison");
  const TermPlayer a{fp,champ,net,argv[5],std::stoi(argv[6])};
  const hv3::Hv3 hv3{fp,champ};
  const auto rows=parallel<Game>(2*pairs,[&](int i) {
    return opp=="hv5" ? play_one(panel,a,hv5,split,start+i/2,i%2) : play_one(panel,a,hv3,split,start+i/2,i%2);
  });
  for (const auto& g:rows) {
    std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<g.pair<<",\"swap\":"<<g.swap
      <<",\"opponent\":\""<<opp<<"\",\"units\":"<<g.units<<",\"plies\":"<<g.plies<<",\"a\":";
    g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
  }
  return 0;
}
} // namespace c1

int main(int argc,char** argv) {
  try { return c1::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
