// Referee audit only. Replay four already scored deals. They are never added
// to a match estimate. Include the native adjudication code for truncation.
#include "arena_checks.h"

namespace b7 {
struct Repeat {
  int pair,swap,plies=0,result=0;
  EndReason end=EndReason::None;
  Side a,b;
};
Repeat repeat(const Panel& panel,const Candidate& a,const hv3::Hv3& b,int index,int swap) {
  const auto d=panel.deal(1,index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<View> v;
  v.reserve(4);
  for (int j=0;j<4;++j) v.emplace_back(observe(s,j,mode(true)));
  Repeat record{index,swap,0,0,EndReason::None,{},{}};
  while (s.result==Result::Ongoing) {
    const int actor=s.to_move;
    const Move m=team_of(actor)==swap ? record.a.play([&]{return a.choose(v[actor]);}) :
                                        record.b.play([&]{return b.choose(v[actor]);});
    expect_value(is_legal(s,m),"repeated illegal choice");
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<4;++j) v[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
    record.end=e.end_reason;
  }
  record.plies=s.ply;
  record.result=int(s.result);
  return record;
}

int replay(int argc,char** argv) {
  expect_value(argc==3,"replay champion net");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const Belief3 champ(argv[1],0.);
  const Native net(argv[2]);
  const Candidate a{fp,champ,net};
  const hv3::Hv3 b{fp,champ};
  constexpr int ids[]={7000,7004,7006,7174};
  const auto runs=parallel<Repeat>(8,[&](int i){return repeat(panel,a,b,ids[i/2],i%2);});
  for (const auto& z:runs) {
    const char* reason=z.end==EndReason::SimultaneousExhaustion ? "SimultaneousExhaustion" :
                       z.end==EndReason::NoLegalActions ? "NoLegalActions" :
                       z.end==EndReason::PlyCap ? "PlyCap" :
                       z.end==EndReason::NoProgressDraw ? "NoProgressDraw" : "TeamEliminated";
    expect_value(z.end!=EndReason::None,"missing end reason");
    std::cout<<"{\"pair\":"<<z.pair<<",\"swap\":"<<z.swap<<",\"plies\":"<<z.plies
             <<",\"result\":"<<z.result<<",\"nodes\":["<<z.a.nodes<<','<<z.b.nodes
             <<"],\"moves\":["<<z.a.moves<<','<<z.b.moves<<"],\"end\":\""<<reason<<"\"}\n";
  }
  return 0;
}
} // namespace b7
int main(int argc,char** argv) {
  try { return b7::replay(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
