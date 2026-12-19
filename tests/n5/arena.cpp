// N5 arena (N5b search-cap slope, N15 yardsticks) around the frozen HV8 player.
// HV8 = C1w (tests/c1w/arena.cpp, JB off) at cap B7_SEARCH_CAP=1496 with B5-0 chooser layouts.
// The C1w arena is included verbatim (its main renamed), so WithTerm (HV5), C1w (HV8), Chooser4,
// cmatch and the isolation harness are the exact HV8 sources. Added here:
//   AltCap = HV8 with options.cap = N5_ALT_CAP (compile argument), everything else identical.
//   HV3 opponent = hv3::Hv3 on the b3-1 belief with the base long_dark profile (as tests/b5/arena.cpp).
// Referee side: only aggregates and library row ids leave this program (no layouts, no ranks).
// Stages (hv3-model net first): checks | parity | manip | n5b <chosen> <split> <start> <pairs> |
//   lib <hv5|hv3> <split> <start> <pairs> | chosen <chosen> hv3 <split> <start> <pairs>
#include "../b7/fie/arena_checks.h"
#include "../hv2/search.h"
#include "../c1w/search.h"
#include "../c1w/registered.h"
#include <cstdlib>
#include <set>
#define main c1w_arena_main_unused
#include "../c1w/arena.cpp"
#undef main

#ifndef N5_ALT_CAP
#error "N5_ALT_CAP is a compile argument"
#endif

namespace n5 {
using namespace b7;
static_assert(N5_ALT_CAP==750 || N5_ALT_CAP==3000,"registered N5b caps");

struct AltCap : C1w {
  AltCap(const FrozenParts& p,const Belief3& c,const Native& n) : C1w(p,c,n,false) { options.cap=N5_ALT_CAP; }
};

// ---------------------------------------------------------------- isolation on every player of this binary
inline int checks(const Panel& panel,const C1w& base,const AltCap& alt,const hv3::Hv3& three) {
  isolation(panel,base);
  isolation(panel,alt);
  const int h=hv3::isolation(three,int(panel.params.at("isolation").integer())+7,48);
  std::cout<<"{\"stage\":\"checks\",\"base_cap\":"<<base.options.cap<<",\"alt_cap\":"<<alt.options.cap
    <<",\"hv3_swaps\":48,\"hv3_identical\":48,\"hv3_contacts\":"<<h<<",\"fallbacks\":"<<fallbacks<<"}"<<std::endl;
  return 0;
}

// ---------------------------------------------------------------- manipulation check (no library deals)
// 64 HV8 self-play games on layouts generated from a fixed seed (not library deals, no scored games);
// decisions at len/4, len/2, 3len/4; base (1496) and alt cap on the same views, call order alternating.
struct ManipRow { Side base,alt; int n=0,changed=0,depth_base=0,depth_alt=0; };
inline int manip(const Panel& panel,const C1w& base,const AltCap& alt) {
  const auto& rules=panel.cfg.rules;
  const auto rows=parallel<ManipRow>(64,[&](int i) {
    Rng rng(mix_seed(0x4E350001ull,uint64_t(i)));
    int8_t ranks[kSeats][kPiecesPerSeat];
    for (auto& r:ranks) generate_layout(r,rng);
    std::vector<Move> tape;
    {
      State s;
      init_state(s,ranks,i%4,rules);
      std::vector<View> seats;
      seats.reserve(4);
      for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
      while (s.result==Result::Ongoing) {
        const auto m=base.choose(seats[s.to_move]).move;
        expect_value(is_legal(s,m),"illegal self-play move");
        tape.push_back(m);
        const auto e=step(s,m,rules);
        for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,base.fp.policy);
      }
    }
    const int len=int(tape.size());
    State s;
    init_state(s,ranks,i%4,rules);
    std::vector<View> seats;
    seats.reserve(4);
    for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
    ManipRow r;
    for (int t:{len/4,len/2,3*len/4}) {
      while (int(s.ply)<t) {
        const auto m=tape[s.ply];
        const auto e=step(s,m,rules);
        for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,base.fp.policy);
      }
      expect_value(s.result==Result::Ongoing,"decision in a finished game");
      const auto& v=seats[s.to_move];
      do1::Choice x,y;
      const auto fb=[&]{ x=base.choose(v); return x; };
      const auto fa=[&]{ y=alt.choose(v); return y; };
      if ((i+r.n)%2) { r.base.play(fb); r.alt.play(fa); } else { r.alt.play(fa); r.base.play(fb); }
      expect_value(is_legal(s,y.move),"alt legality");
      r.changed+=!(x.move==y.move); r.depth_base+=x.depth; r.depth_alt+=y.depth; ++r.n;
    }
    return r;
  });
  Side b,a;
  int n=0,changed=0;
  long long db=0,da=0;
  for (const auto& r:rows) { b.add(r.base); a.add(r.alt); n+=r.n; changed+=r.changed; db+=r.depth_base; da+=r.depth_alt; }
  std::cout<<std::setprecision(8)<<"{\"stage\":\"manip\",\"decisions\":"<<n<<",\"base_cap\":"<<base.options.cap
    <<",\"alt_cap\":"<<alt.options.cap<<",\"nodes_ratio\":"<<double(a.nodes)/b.nodes<<",\"ms_ratio\":"<<a.ms/b.ms
    <<",\"nodes_per_move\":["<<double(b.nodes)/b.moves<<','<<double(a.nodes)/a.moves<<"],\"mean_depth\":["
    <<double(db)/n<<','<<double(da)/n<<"],\"changed\":"<<changed<<",\"fallbacks\":"<<fallbacks<<",\"base\":";
  b.emit(); std::cout<<",\"alt\":"; a.emit(); std::cout<<"}"<<std::endl;
  return 0;
}

// ---------------------------------------------------------------- library-deal games, any opponent
template<class A,class B>
inline Game lmatch(const Panel& panel,const A& a,const B& b,int split,int index,int swap) {
  const auto d=panel.deal(split,index);
  const auto& rules=panel.cfg.rules;
  State s;
  init_state(s,d.ranks,d.first,rules);
  std::vector<View> seats;
  seats.reserve(4);
  for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
  const auto ours=[&](int actor) {return team_of(actor)==swap;};
  Game g;
  while (s.result==Result::Ongoing) {
    const int v=s.to_move;
    const auto m=ours(v) ? g.a.play([&]{return a.choose(seats[v]);}) : g.b.play([&]{return b.choose(seats[v]);});
    expect_value(is_legal(s,m),"illegal match move");
    const auto e=step(s,m,rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
  }
  g.result=int(s.result); g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  expect_value(g.a.moves+g.b.moves==g.plies && g.result>0 && !fallbacks,"incomplete game");
  return g;
}

inline void emit_lib(const Game& g,int split,int id,int swap,const char* opp) {
  std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<id<<",\"swap\":"<<swap
    <<",\"mode\":\"library\",\"candidate\":\"hv8\",\"opponent\":\""<<opp<<"\",\"result\":"<<g.result
    <<",\"units\":"<<g.units<<",\"plies\":"<<g.plies<<",\"fallbacks\":0,\"a\":";
  g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
}

// Registered before any game (ops/deals.json N5b / N15 allocations), 150 pairs each.
inline bool registered(const std::string& stage,const std::string& opp,int split,int start,int pairs) {
  if (split!=1 || pairs!=150) return false;
  if (stage=="n5b") return (N5_ALT_CAP==750 && start==17600) || (N5_ALT_CAP==3000 && start==17750);
  if (stage=="lib") return (opp=="hv5" && start==17900) || (opp=="hv3" && start==18050);
  if (stage=="chosen") return opp=="hv3" && start==18200;
  return false;
}

int run(int argc,char** argv) {
#ifndef B7_OBSERVE_CATCH
  throw std::runtime_error("require instrumented HV3 build");
#endif
  expect_value(argc>=4,"stage hv3-model net [...]");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const auto& opt=fp.policy.options;
  expect_value(fp.policy.variant=="long_dark" && opt.cap==1930 && opt.depth==8 && opt.width==2 &&
               opt.roots==18 && panel.cfg.nodes==65536 && fp.policy.shrink==1.1,"profile mismatch");
  expect_value(!env_jb(),"JB must be off (HV8)");
  const Belief3 champ(argv[2],0.);
  const Native net(argv[3]);
  const C1w hv8{fp,champ,net,false};
  expect_value(hv8.options.cap==1496,"HV8 cap");
  const AltCap alt{fp,champ,net};
  const hv3::Hv3 three{fp,champ};
  const WithTerm hv5{fp,champ,net};
  const std::string stage=argv[1];
  if (stage=="checks" && argc==4) return checks(panel,hv8,alt,three);
  if (stage=="parity" && argc==4) return parity(panel,hv8);  // C1w stage: HV5 fingerprint + search copy
  if (stage=="manip" && argc==4) return manip(panel,hv8,alt);
  if (stage=="n5b" && argc==8) {
    // A = HV8 at the alternative cap, B = HV8 at 1496; chooser rows bound to seats, programs swap per pair.
    const int split=std::stoi(argv[5]),start=std::stoi(argv[6]),pairs=std::stoi(argv[7]);
    expect_value(registered(stage,"",split,start,pairs),"unregistered comparison");
    const Chooser4 ch(panel,argv[4]);
    const C1w& b=hv8;
    const auto games=parallel<CGame>(2*pairs,[&](int i){return cmatch(panel,ch,alt,b,split,start+i/2,i%2);});
    const std::string opp="hv8_cap1496_vs_cap"+std::to_string(N5_ALT_CAP);
    for (int i=0;i<2*pairs;++i) games[i].emit2(split,start+i/2,i%2,opp.c_str());
    return 0;
  }
  if (stage=="lib" && argc==8) {
    const std::string opp=argv[4];
    const int split=std::stoi(argv[5]),start=std::stoi(argv[6]),pairs=std::stoi(argv[7]);
    expect_value(registered(stage,opp,split,start,pairs),"unregistered comparison");
    std::vector<Game> games;
    if (opp=="hv5") games=parallel<Game>(2*pairs,[&](int i){return lmatch(panel,hv8,hv5,split,start+i/2,i%2);});
    else games=parallel<Game>(2*pairs,[&](int i){return lmatch(panel,hv8,three,split,start+i/2,i%2);});
    for (int i=0;i<2*pairs;++i) emit_lib(games[i],split,start+i/2,i%2,opp.c_str());
    return 0;
  }
  if (stage=="chosen" && argc==9) {
    const std::string opp=argv[5];
    const int split=std::stoi(argv[6]),start=std::stoi(argv[7]),pairs=std::stoi(argv[8]);
    expect_value(registered(stage,opp,split,start,pairs),"unregistered comparison");
    const Chooser4 ch(panel,argv[4]);
    const auto games=parallel<CGame>(2*pairs,[&](int i){return cmatch(panel,ch,hv8,three,split,start+i/2,i%2);});
    for (int i=0;i<2*pairs;++i) games[i].emit2(split,start+i/2,i%2,"hv3");
    return 0;
  }
  throw std::runtime_error("unknown stage or arguments");
}
} // namespace n5

int main(int argc,char** argv) {
  try { return n5::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
