// B5-DO arena (double-open). Referee only: aggregate outcomes, timings, work and library row ids.
// The player is HV6 exactly as data/derived/hv2/m1a.exe binds it with HV3_MODEL=b3-0.bin and OPT_CAP=1250:
// the archived HV6 Hv2 (archive/lab/hv6/src, rebuilt in build/hv6src by tests/b5do/build.py) with the b3-0
// root belief passed per instance (keep 0, as hv3_belief() with HV3_KEEP unset), HV1's double-open options
// with cap 1250, and the HV2 term v1-0-gbdt k 19.95. Behaviour-changing environment variables are refused.
// Candidate = HV6 whose two seats play layouts drawn from the B5-DO chosen list (tests/b5do/chooser.py,
// split-0 R1-R4 top 10%, fitted on split-0 double-open self-play only); opponent = HV6 (screen, confirm)
// or frozen HV1 (anchor) on the library deal. The chooser input is (split, pair) only.
// Usage:
//   arena check <b3> <chosen>                                isolation, visible control, chooser determinism
//   arena repro <b3> <split> <begin> <pairs>                 HV6 vs HV1, fields as m1a.exe play (registered 2 4000 16)
//   arena self <b3> <begin> <end>                            HV6 self-play, split 0 library deals, records to hv2/j2
//   arena table <group> <begin> <end>                        deals table of finished split-0 double-open records
//   arena play <b3> <chosen> <hv6|hv1> <split> <start> <pairs>
#include "hv6src/player.h"
#include "hv6src/record.h"
#include "../hv1/frozen.h"
#include <atomic>
#include <cstdlib>
#include <future>
#include <iomanip>
#include <numeric>
#include <set>

namespace hv2 {
constexpr int Cap=1250,TermCenti=1995;
constexpr uint64_t ChooserSeed=0xB5D00001ull;
const auto Vis=mode(false);

template<class T,class F> std::vector<T> parallel(int n,F run) {
  std::atomic<int> next{0};
  std::vector<T> rows(n);
  std::vector<std::future<void>> jobs;
  for (int w=0;w<32;++w) jobs.push_back(std::async(std::launch::async,[&] {
    for (;;) {
      const int i=next.fetch_add(1);
      if (i>=n) break;
      rows[i]=run(i);
    }
  }));
  for (auto& job:jobs) job.get();
  return rows;
}

inline void refuse_environment() {
  for (const char* k:{"HV3_MODEL","HV3_KEEP","HV3_SEATS","OPT_DEPTH","OPT_WIDTH","OPT_CAP","OPT_ROOTS","NODE_SCALE",
                      "VOI_MASK","VOI_ALPHA","VOI_WRONG","VOI_RATE","VOI_DEBUG","NO_REFINE","BELIEF_TAU","READER_PUB",
                      "INFO_K","INFO_CONCEAL","INFO2_K","TIE_EPS","TIE_RANDOM","CONCEAL_K","ANTI_EPS","ANTI_LOG",
                      "BLUFF_EPS","FOCUS_K","THREAT_EXT","RISK","KNOWN_WIDTH","SKIP_PARITY"}) {
#pragma warning(suppress:4996)
    if (std::getenv(k)) throw std::runtime_error(std::string("behaviour-changing environment variable set: ")+k);
  }
}

struct Parts {
  const Panel panel;
  const FrozenParts fp{panel,false};
  const Belief3 b3;
  const Value term{"v1-0-gbdt",.01*TermCenti};
  const Options opt;
  const Hv2 hv6;
  static Options options(const FrozenParts& f) {
    Options o=f.policy.options;
    expect_value(!f.dark && f.policy.variant=="even_open" && o.cap==2000 && o.depth==8 && o.width==2 &&
                 o.roots==18 && f.policy.cfg.nodes==65536,"double-open HV1 profile");
    o.cap=Cap;
    return o;
  }
  explicit Parts(const std::string& b3_file)
    : b3(b3_file,0.),opt(options(fp)),hv6{fp,term,false,&b3,&opt} {
    expect_value(term.type==1 && term.k==.01*TermCenti,"HV2 double-open term v1-0-gbdt");
  }
};

struct Side {
  double ms=0;
  long long nodes=0;
  int moves=0;
  template<class F> Move play(F choose) {
    const auto start=Clock::now();
    const auto x=choose();
    ms+=hv::ms(start);
    nodes+=x.nodes; ++moves;
    expect_value(std::isfinite(x.value),"nonfinite choice");
    return x.move;
  }
  void emit() const { std::cout<<'['<<moves<<','<<ms<<','<<nodes<<']'; }
};

// ---- Chooser: a referee-side table of library row ids, input (split, pair) only ----
struct Chooser {
  std::vector<int> list;
  uint64_t hash=0;
  Chooser(const Panel& panel,const std::string& file) {
    std::ifstream in(file);
    for (int x;in>>x;) list.push_back(x);
    expect_value(in.eof() && list.size()>=2,"chosen list");
    hash=fnv1a(list.data(),list.size()*sizeof(int));
    const auto& pool=panel.pools[0];
    for (int i:list) {
      expect_value(std::find(pool.begin(),pool.end(),i)!=pool.end(),"chosen layout outside split 0");
      int8_t row[kPiecesPerSeat];
      std::copy(panel.rows[i].begin(),panel.rows[i].end(),row);
      expect_value(valid_layout(row),"chosen layout rejected by the rules core");
    }
  }
  std::array<int,2> pick(int split,int pair) const {
    Rng rng(mix_seed(ChooserSeed,uint64_t(split)*1000003ull+uint64_t(pair)));
    const auto n=uint32_t(list.size());
    const int a=list[rng.below(n)];
    int b;
    do { b=list[rng.below(n)]; } while (b==a);
    return {a,b};
  }
};

// ---- Reproduction: HV6 vs frozen HV1, the m1a.exe play loop ----
struct Clone { int pair=0,swap=0,result=0,plies=0,units=0,first_loss=-1; Side side[2]; };
Clone clone_game(const Parts& P,const hv::Bundle& hv1,int split,int index,int swap) {
  Clone g; g.pair=index; g.swap=swap;
  const auto d=P.panel.deal(split,index);
  State s;
  init_state(s,d.ranks,d.first,P.panel.cfg.rules);
  std::vector<Seat> mine;
  std::vector<hv::Player> theirs;
  mine.reserve(kSeats); theirs.reserve(kSeats);
  for (int j=0;j<kSeats;++j) { const auto v=observe(s,j,Vis); mine.emplace_back(v,false); theirs.emplace_back(hv1,v); }
  const auto ours=[&](int seat){return team_of(seat)==swap;};
  while (s.result==Result::Ongoing) {
    const int a=s.to_move,k=ours(a) ? 0 : 1;
    const auto m=g.side[k].play([&]{return k==0 ? P.hv6.choose(mine[a]) : theirs[a].choose();});
    expect_value(is_legal(s,m),"illegal match move");
    const auto e=step(s,m,P.panel.cfg.rules);
    for (int j=0;j<kSeats;++j) {
      const auto v=observe(s,j,Vis);
      if (ours(j)) mine[j].advance(v,e.move,e.outcome,P.fp.policy); else theirs[j].advance(v,e.move,e.outcome);
      if (e.exit_reason[j]==ExitReason::FlagRemoved && g.first_loss<0) g.first_loss=ours(j) ? 0 : 1;
    }
  }
  g.plies=s.ply; g.result=int(s.result);
  const bool decided=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=!decided ? 1 : 2*int((s.result==Result::Team0Wins)==(swap==0));
  return g;
}

// ---- HV6 self-play on split-0 library deals (chooser fitting data) ----
struct SelfGame { Record r; Side side; std::array<int,4> idx{}; int first=0; };
SelfGame self_game(const Parts& P,int index) {
  SelfGame g;
  g.r.dark=0; g.r.split=0; g.r.index=index;
  const auto d=P.panel.deal(0,index);
  for (int s=0;s<kSeats;++s) g.idx[s]=d.indices[s];
  g.first=d.first;
  State s;
  init_state(s,d.ranks,d.first,P.panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,Vis),false);
  while (s.result==Result::Ongoing) {
    const auto m=g.side.play([&]{return P.hv6.choose(seats[s.to_move]);});
    expect_value(is_legal(s,m),"illegal self-play move");
    const auto e=step(s,m,P.panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,Vis),e.move,e.outcome,P.fp.policy);
    g.r.moves.push_back(m);
  }
  g.r.result=int(s.result);
  return g;
}

void header(const Panel& panel) {
  const auto& board=Board::get();
  std::cout<<"{\"slots\":[";
  for (int k=0;k<kPiecesPerSeat;++k) {
    const auto& n=board.node(layout_slot_node(0,k));
    std::cout<<(k?",":"")<<"["<<int(n.r)<<","<<int(n.c)<<","<<int(n.kind)<<"]";
  }
  std::cout<<"],\"rows\":"<<panel.rows.size()<<",\"pools\":[";
  for (int s=0;s<3;++s) {
    std::cout<<(s?",":"")<<"[";
    for (size_t i=0;i<panel.pools[s].size();++i) std::cout<<(i?",":"")<<panel.pools[s][i];
    std::cout<<"]";
  }
  std::cout<<"]}\n";
}

// Deals table from finished records: re-derive the deal, replay the public move list through the rules core
// and require the recorded result (so a record that was not played from its library deal is rejected).
void table(const Panel& panel,const std::string& group,int begin,int end) {
  header(panel);
  for (int id=begin;id<end;++id) {
    const auto path=Record::path(group,0,id);
    if (!std::filesystem::exists(path)) continue;
    const auto r=Record::load(path);
    expect_value(r.dark==0 && r.split==0 && r.index==id,"record schema");
    const auto d=panel.deal(0,id);
    State s;
    init_state(s,d.ranks,d.first,panel.cfg.rules);
    for (const auto& m:r.moves) {
      expect_value(s.result==Result::Ongoing && is_legal(s,m),"record does not replay from its deal");
      step(s,m,panel.cfg.rules);
    }
    expect_value(int(s.result)==r.result,"record result");
    std::cout<<"{\"g\":"<<id<<",\"split\":0,\"first\":"<<d.first<<",\"idx\":["<<d.indices[0]<<","<<d.indices[1]
      <<","<<d.indices[2]<<","<<d.indices[3]<<"],\"result\":"<<r.result<<",\"plies\":"<<r.moves.size()<<"}\n";
  }
}

// ---- Checks: isolation (enemy truth swaps), visible control, chooser determinism ----
int swapped(const Parts& P,int i) {
  const int viewer=i%4,first=(viewer+1)%4;
  Rng rng(mix_seed(P.panel.params.at("isolation").integer(),i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State a,b;
  init_state(a,ranks,first,P.panel.cfg.rules);
  for (int s=0;s<4;++s) {
    const bool change=i%3==0 ? s==(viewer+1)%4 : i%3==1 ? s==(viewer+3)%4 : team_of(s)!=team_of(viewer);
    if (!change) continue;
    generate_layout(ranks[s],rng);
    expect_value(!std::equal(ranks[s],ranks[s]+kPiecesPerSeat,a.rank_of+s*kPiecesPerSeat),"swap not applied");
  }
  init_state(b,ranks,first,P.panel.cfg.rules);
  Seat x(observe(a,viewer,Vis),false),y(observe(b,viewer,Vis),false);
  expect_value(same_observation(x.history.view,y.history.view),"initial mismatch");
  const int hits=common_prefix(a,b,x,y,P.fp.policy,viewer,Vis,rng,1+4*(i%3));
  expect_value(a.to_move==viewer && same_observation(x.history.view,y.history.view),"public prefix mismatch");
  const auto u=P.hv6.choose(x),w=P.hv6.choose(y),z=P.hv6.choose(x);
  expect_value(identical(u,w) && identical(u,z) && is_legal(a,u.move) && is_legal(b,w.move),"isolation or repeat");
  return int(hits>0);
}

int visible(const Parts& P,int i) {
  const int viewer=i%4;
  Rng rng(mix_seed(P.panel.params.at("isolation").integer()+1,i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State s,t;
  init_state(s,ranks,viewer,P.panel.cfg.rules);
  generate_layout(ranks[viewer],rng);
  init_state(t,ranks,viewer,P.panel.cfg.rules);
  const auto x=observe(s,viewer,Vis),y=observe(t,viewer,Vis);
  expect_value(!same_observation(x,y),"visible intervention missing");
  const auto p=P.hv6.choose(Seat(x,false)),q=P.hv6.choose(Seat(y,false));
  expect_value(is_legal(s,p.move) && is_legal(t,q.move),"visible move");
  return int(!(p.move==q.move));
}

void checks(const Parts& P,const Chooser& chooser) {
  const auto s=parallel<int>(48,[&](int i){return swapped(P,i);});
  const auto c=parallel<int>(32,[&](int i){return visible(P,i);});
  const int hits=std::accumulate(s.begin(),s.end(),0),control=std::accumulate(c.begin(),c.end(),0);
  expect_value(hits>0 && control>0,"isolation controls");
  std::set<int> used;
  int repeats=0;
  for (int split=1;split<3;++split) for (int pair=0;pair<20000;++pair) {
    const auto x=chooser.pick(split,pair),y=chooser.pick(split,pair);
    expect_value(x==y && x[0]!=x[1],"chooser repeat");
    used.insert(x[0]); used.insert(x[1]); ++repeats;
  }
  std::cout<<"{\"isolation\":48,\"per_class\":16,\"repeat\":48,\"contacts\":"<<hits<<",\"visible\":32,\"visible_changed\":"
    <<control<<",\"chooser_repeats\":"<<repeats<<",\"chooser_rows_used\":"<<used.size()<<",\"chosen\":"<<chooser.list.size()
    <<",\"chosen_fnv\":\""<<chooser.hash<<"\"}"<<std::endl;
}

// ---- Matches: candidate (HV6 on chosen layouts) vs HV6 or frozen HV1 on the library deal ----
struct Played {
  int result=0,units=0,plies=0,first_out=-1,first_ply=-1;
  std::array<int,4> ids{};
  Side a,b;
};
Played match(const Parts& P,const Chooser& chooser,const hv::Bundle* hv1,int split,int index,int swap) {
  const auto d=P.panel.deal(split,index);
  int8_t ranks[kSeats][kPiecesPerSeat];
  Played g;
  for (int s=0;s<kSeats;++s) { std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]); g.ids[s]=d.indices[s]; }
  const auto ours=[&](int actor){return team_of(actor)==swap;};
  const auto c=chooser.pick(split,index);
  int k=0;
  for (int s=0;s<kSeats;++s) if (ours(s)) {
    const auto& row=P.panel.rows[c[k]];
    std::copy(row.begin(),row.end(),ranks[s]);
    g.ids[s]=c[k++];
    expect_value(valid_layout(ranks[s]),"chosen layout rejected");
  }
  expect_value(k==2,"candidate seats");
  State s;
  init_state(s,ranks,d.first,P.panel.cfg.rules);
  for (int v=0;v<kSeats;++v)
    expect_value(std::equal(ranks[v],ranks[v]+kPiecesPerSeat,s.rank_of+v*kPiecesPerSeat),"deployment not applied");
  std::vector<Seat> seats;
  std::vector<hv::Player> original;
  seats.reserve(kSeats); original.reserve(kSeats);
  for (int v=0;v<kSeats;++v) {
    const auto o=observe(s,v,Vis);
    seats.emplace_back(o,false);
    if (hv1) original.emplace_back(*hv1,o);
  }
  while (s.result==Result::Ongoing) {
    const int v=s.to_move;
    const auto m=ours(v) ? g.a.play([&]{return P.hv6.choose(seats[v]);}) :
      g.b.play([&]{return hv1 ? original[v].choose() : P.hv6.choose(seats[v]);});
    expect_value(is_legal(s,m),"illegal match move");
    const auto e=step(s,m,P.panel.cfg.rules);
    for (int j=0;j<kSeats;++j) {
      const auto o=observe(s,j,Vis);
      if (!ours(j) && hv1) original[j].advance(o,m,e.outcome); else seats[j].advance(o,m,e.outcome,P.fp.policy);
      if (g.first_ply<0 && (e.eliminated_mask & (1<<j))) { g.first_ply=s.ply; g.first_out=int(ours(j)); }
    }
  }
  g.result=int(s.result); g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  expect_value(g.a.moves+g.b.moves==g.plies && g.result>0,"incomplete game");
  return g;
}

// Registered before any game (ops/deals.json B5-DO allocation; split 2 4000+16 pairs = used HV6 confirm deals,
// replayed only to prove this binary reproduces frozen HV6 move for move; not a comparison).
bool registered(const std::string& opp,int split,int start,int pairs) {
  if (opp=="hv1") return split==1 && start==15250 && pairs==150;
  if (opp!="hv6") return false;
  if (split==2) return start==8500 && pairs==450;
  return split==1 && pairs==150 && (start==16500 || start==16650 || start==16800);
}

int run(int argc,char** argv) {
  expect_value(argc>=3,"see usage");
  refuse_environment();
  const std::string stage=argv[1];
  if (stage=="table" && argc==5) {
    const Panel panel;
    const std::string group=argv[2];
    expect_value(group=="g3" || group=="j2","known double-open self-play groups");
    table(panel,group,std::stoi(argv[3]),std::stoi(argv[4]));
    return 0;
  }
  const Parts P(argv[2]);
  if (stage=="check" && argc==4) { checks(P,Chooser(P.panel,argv[3])); return 0; }
  if (stage=="repro" && argc==6) {
    const int split=std::stoi(argv[3]),begin=std::stoi(argv[4]),pairs=std::stoi(argv[5]);
    expect_value(split==2 && begin==4000 && pairs==16,"registered reproduction range");
    const hv::Bundle hv1(false);
    const auto rows=parallel<Clone>(2*pairs,[&](int i){return clone_game(P,hv1,split,begin+i/2,i%2);});
    for (const auto& g:rows) {
      std::cout<<std::setprecision(10)<<"{\"pair\":"<<g.pair<<",\"swap\":"<<g.swap<<",\"result\":"<<g.result
        <<",\"plies\":"<<g.plies<<",\"units\":"<<g.units<<",\"first_loss\":"<<g.first_loss;
      for (int k=0;k<2;++k) std::cout<<",\""<<(k ? "hv1" : "hv2")<<"\":["<<g.side[k].moves<<','<<g.side[k].ms<<','
        <<g.side[k].nodes<<']';
      std::cout<<"}"<<std::endl;
    }
    return 0;
  }
  if (stage=="self" && argc==5) {
    const int begin=std::stoi(argv[3]),end=std::stoi(argv[4]);
    expect_value(begin>=30000 && end<=40000 && begin<end,"j2 allocation (split 0 30000-39999)");
    const auto rows=parallel<SelfGame>(end-begin,[&](int i){return self_game(P,begin+i);});
    for (const auto& g:rows) {
      g.r.save("j2");
      std::cout<<std::setprecision(10)<<"{\"g\":"<<g.r.index<<",\"split\":0,\"first\":"<<g.first<<",\"idx\":["<<g.idx[0]
        <<","<<g.idx[1]<<","<<g.idx[2]<<","<<g.idx[3]<<"],\"result\":"<<g.r.result<<",\"plies\":"<<g.r.moves.size()
        <<",\"ms\":"<<g.side.ms<<",\"nodes\":"<<g.side.nodes<<",\"moves\":"<<g.side.moves<<"}"<<std::endl;
    }
    return 0;
  }
  expect_value(stage=="play" && argc==8,"unknown stage or arguments");
  const Chooser chooser(P.panel,argv[3]);
  const std::string opp=argv[4];
  const int split=std::stoi(argv[5]),start=std::stoi(argv[6]),pairs=std::stoi(argv[7]);
  expect_value(registered(opp,split,start,pairs),"unregistered comparison");
  std::unique_ptr<hv::Bundle> hv1;
  if (opp=="hv1") hv1=std::make_unique<hv::Bundle>(false);
  const auto rows=parallel<Played>(2*pairs,[&](int i){return match(P,chooser,hv1.get(),split,start+i/2,i%2);});
  for (int i=0;i<2*pairs;++i) {
    const auto& g=rows[i];
    std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<start+i/2<<",\"swap\":"<<i%2
      <<",\"mode\":\"chosen\",\"opponent\":\""<<opp<<"\",\"chosen_fnv\":\""<<chooser.hash<<"\",\"result\":"<<g.result
      <<",\"units\":"<<g.units<<",\"plies\":"<<g.plies<<",\"first_out_a\":"<<g.first_out<<",\"first_out_ply\":"
      <<g.first_ply<<",\"rows\":["<<g.ids[0]<<','<<g.ids[1]<<','<<g.ids[2]<<','<<g.ids[3]<<"],\"a\":";
    g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
