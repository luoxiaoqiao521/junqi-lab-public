// N9 arena (double-open). HV9 player = HV6 exactly as tests/b5do/arena.cpp binds it (archived sources restored to
// build/hv6src, b3-0 root belief, cap 1250, HV2 term v1-0-gbdt k 19.95). Candidate = the same HV6 with the HV2 term
// weight set to 0 (Value::term returns 0) and the direct-win term added through HV6's own leaf hook:
// leaf = u + k*r, r = 0.5*(D(us)-D(them)) - b*hand/10 (form S) or D(us) - (a + b*hand/10) (form O), = C1w's eval.
// Referee side: aggregates only. Constants come from the command line (tests/n9/run.py reads tests/n9/config.json).
// Stages (b3 path first):
//   hookparity                 HV6 term routed through the hook (k 19.95, value k 0) == HV6, 256 j2 decisions
//   rows <name> <form> <a> <b> <rows.f32> <pairs> <out.f64>         C++ r on stored rows (Python parity)
//   gate <chosen> <name> <form> <a> <b> <k_centi> <cap>                 change rate and time, dev split 1 19250-19449
//   check <chosen> <name> <form> <a> <b> <k_centi>                  isolation, visible control, chooser, mirror
//   play <chosen> <name> <form> <a> <b> <k_centi> <split> <start> <pairs>   candidate vs HV9, both chooser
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
constexpr uint64_t ChooserSeed=0xB5D00001ull;  // B5-DO chooser seed (HV9 protocol)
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

inline void refuse_environment() {  // = tests/b5do/arena.cpp
  for (const char* k:{"HV3_MODEL","HV3_KEEP","HV3_SEATS","OPT_DEPTH","OPT_WIDTH","OPT_CAP","OPT_ROOTS","NODE_SCALE",
                      "VOI_MASK","VOI_ALPHA","VOI_WRONG","VOI_RATE","VOI_DEBUG","NO_REFINE","BELIEF_TAU","READER_PUB",
                      "INFO_K","INFO_CONCEAL","INFO2_K","TIE_EPS","TIE_RANDOM","CONCEAL_K","ANTI_EPS","ANTI_LOG",
                      "BLUFF_EPS","FOCUS_K","THREAT_EXT","RISK","KNOWN_WIDTH","SKIP_PARITY"}) {
#pragma warning(suppress:4996)
    if (std::getenv(k)) throw std::runtime_error(std::string("behaviour-changing environment variable set: ")+k);
  }
}

// ---- leaf terms through HV6's LeafHook ----
struct Direct {
  const Value model;
  char form;
  double a,b,k;
  Direct(const std::string& name,char f,double a_hand,double b_hand,int k_centi)
    : model(name,1.),form(f),a(a_hand),b(b_hand),k(.01*k_centi) {
    expect_value(model.type==1 && (form=='O' || form=='S') && std::isfinite(a) && std::isfinite(b) && b>0 &&
                 k_centi>0,"direct win term");
  }
  double r(const std::array<float,kFeatures>& us,const std::array<float,kFeatures>& them) const {
    const double h=us[2*kSide+3]/10.;
    if (form=='O') return model.logit(us)-(a+b*h);
    return .5*(model.logit(us)-model.logit(them))-b*h;
  }
};
struct DirectHook : LeafHook {
  const Direct& d; int team,viewer; const Values& values;
  DirectHook(const Direct& x,int t,int v,const Values& vals) : d(x),team(t),viewer(v),values(vals) {}
  double leaf(const Position& p,double u) override {
    std::array<float,kFeatures> us,them;
    both_features(p,team,viewer,u,values,us,them);
    return u+d.k*d.r(us,them);
  }
};
// Parity control: HV6's own HV2 term routed through the hook (must reproduce HV6 exactly).
struct TermHook : LeafHook {
  const Value& v; int team,viewer; const Values& values;
  TermHook(const Value& x,int t,int vw,const Values& vals) : v(x),team(t),viewer(vw),values(vals) {}
  double leaf(const Position& p,double u) override { return u+v.term(p,team,viewer,u,values); }
};
using Factory=std::function<std::unique_ptr<LeafHook>(const Position&,const History&,const Activity&,int)>;

struct Parts {
  const Panel panel;
  const FrozenParts fp{panel,false};
  const Belief3 b3;
  const Value term{"v1-0-gbdt",.01*TermCenti};
  const Value zero{"v1-0-gbdt",0.};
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
    expect_value(term.type==1 && term.k==.01*TermCenti && zero.k==0 && zero.fingerprint==term.fingerprint,
                 "HV2 double-open term v1-0-gbdt");
  }
};

struct Candidate {
  const Parts& P;
  Direct d;
  Options opt;  // HV9's options with the candidate's own node cap (time matching, prereg amendment 1)
  Factory make;
  Hv2 player;
  Candidate(const Parts& p,const std::string& name,char form,double a,double b,int k,int cap)
    : P(p),d(name,form,a,b,k),opt(with_cap(p.opt,cap)),
      make([this](const Position&,const History&,const Activity&,int viewer) -> std::unique_ptr<LeafHook> {
        return std::make_unique<DirectHook>(d,team_of(viewer),viewer,P.fp.policy.cfg.value.values);
      }),
      player{P.fp,P.zero,false,&P.b3,&opt,&make} {}
  static Options with_cap(const Options& o,int cap) {
    expect_value(cap>=600 && cap<=Cap,"candidate cap");
    Options x=o; x.cap=cap; return x;
  }
  do1::Choice choose(const Seat& s) const { return player.choose(s); }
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
  void add(const Side& x) { ms+=x.ms; nodes+=x.nodes; moves+=x.moves; }
  void emit() const { std::cout<<'['<<moves<<','<<ms<<','<<nodes<<']'; }
};

// ---- both-chooser draw (HV9 list): four distinct rows per pair; team 0 seats 0,2 <- rows 0,1; team 1 seats 1,3 <- 2,3
struct Chooser4 {
  std::vector<int> list;
  uint64_t hash=0;
  Chooser4(const Panel& panel,const std::string& file) {
    std::ifstream in(file);
    for (int x;in>>x;) list.push_back(x);
    expect_value(in.eof() && list.size()==89,"chosen list");
    hash=fnv1a(list.data(),list.size()*sizeof(int));
    const auto& pool=panel.pools[0];
    for (int i:list) {
      expect_value(std::find(pool.begin(),pool.end(),i)!=pool.end(),"chosen layout outside split 0");
      int8_t row[kPiecesPerSeat];
      std::copy(panel.rows[i].begin(),panel.rows[i].end(),row);
      expect_value(valid_layout(row),"chosen layout rejected by the rules core");
    }
  }
  std::array<int,4> pick(int split,int pair) const {
    Rng rng(mix_seed(ChooserSeed,uint64_t(split)*1000003ull+uint64_t(pair)));
    const auto n=uint32_t(list.size());
    std::array<int,4> r{};
    for (int k=0;k<4;++k) {
      int x;
      do { x=list[rng.below(n)]; } while (std::find(r.begin(),r.begin()+k,x)!=r.begin()+k);
      r[k]=x;
    }
    return r;
  }
};

struct Game {
  int result=0,units=0,plies=0;
  std::array<int,4> ids{};
  uint64_t moves_hash=0xCBF29CE484222325ull;
  Side a,b;
  std::vector<Move> moves;  // kept for review records (rvself)
};
template<class A,class B>
Game cmatch(const Parts& P,const Chooser4& ch,const A& a,const B& b,int split,int index,int swap) {
  const auto d=P.panel.deal(split,index);
  const auto c=ch.pick(split,index);
  int8_t ranks[kSeats][kPiecesPerSeat];
  Game g;
  for (int s=0;s<kSeats;++s) {
    const int k=team_of(s)==0 ? s/2 : 2+s/2;
    std::copy(P.panel.rows[c[k]].begin(),P.panel.rows[c[k]].end(),ranks[s]);
    g.ids[s]=c[k];
    expect_value(valid_layout(ranks[s]),"chosen layout rejected");
  }
  State s;
  init_state(s,ranks,d.first,P.panel.cfg.rules);
  for (int v=0;v<kSeats;++v)
    expect_value(std::equal(ranks[v],ranks[v]+kPiecesPerSeat,s.rank_of+v*kPiecesPerSeat),"deployment not applied");
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,Vis),false);
  const auto ours=[&](int actor){return team_of(actor)==swap;};
  while (s.result==Result::Ongoing) {
    const int v=s.to_move;
    const auto m=ours(v) ? g.a.play([&]{return a.choose(seats[v]);}) : g.b.play([&]{return b.choose(seats[v]);});
    expect_value(is_legal(s,m),"illegal match move");
    g.moves_hash=fnv1a(&m,sizeof(m),g.moves_hash);
    hv2::prof().seen.clear();  // TM1: HV6 diagnostic set grows without bound in long processes (timing only)
    g.moves.push_back(m);
    const auto e=step(s,m,P.panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,Vis),e.move,e.outcome,P.fp.policy);
  }
  g.result=int(s.result); g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  expect_value(g.a.moves+g.b.moves==g.plies && g.result>0,"incomplete game");
  return g;
}

// ---- seats replayed to a ply of a finished split-0 double-open record (j2 = HV6 self-play)
struct Replay {
  const Parts& P;
  Record r;
  State s;
  std::vector<Seat> seats;
  Replay(const Parts& p,int index) : P(p),r(Record::load(Record::path("j2",0,index))) {
    expect_value(r.dark==0 && r.split==0 && r.index==index,"j2 record");
    const auto d=P.panel.deal(0,index);
    init_state(s,d.ranks,d.first,P.panel.cfg.rules);
    seats.reserve(kSeats);
    for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,Vis),false);
  }
  const Seat& seek(int t) {
    while (int(s.ply)<t) {
      const auto m=r.moves[s.ply];
      expect_value(s.result==Result::Ongoing && is_legal(s,m),"replay");
      const auto e=step(s,m,P.panel.cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,Vis),e.move,e.outcome,P.fp.policy);
    }
    return seats[s.to_move];
  }
};

int hookparity(const Parts& P) {
  Factory make=[&](const Position&,const History&,const Activity&,int viewer) -> std::unique_ptr<LeafHook> {
    return std::make_unique<TermHook>(P.term,team_of(viewer),viewer,P.fp.policy.cfg.value.values);
  };
  const Hv2 routed{P.fp,P.zero,false,&P.b3,&P.opt,&make};
  const auto rows=parallel<std::array<long long,2>>(64,[&](int i) {
    Replay g(P,35000+i);
    std::array<long long,2> out{};
    for (int k=0;k<4;++k) {
      const auto& v=g.seek((2*k+1)*int(g.r.moves.size())/8);
      const auto x=P.hv6.choose(v),y=routed.choose(v);
      out[0]+=identical(x,y); out[1]+=x.nodes;
    }
    return out;
  });
  long long same=0,nodes=0;
  for (const auto& r:rows) { same+=r[0]; nodes+=r[1]; }
  std::cout<<"{\"stage\":\"hookparity\",\"decisions\":256,\"identical\":"<<same<<",\"nodes\":"<<nodes<<"}"<<std::endl;
  expect_value(same==256,"hook routing differs from HV6");
  return 0;
}

int rows(const Candidate& c,const std::string& src,int pairs,const std::string& dst) {
  constexpr int kRowCols=kFeatures+6;
  std::ifstream in(src,std::ios::binary);
  std::ofstream out(dst,std::ios::binary);
  std::vector<float> row(2*kRowCols);
  for (int i=0;i<pairs;++i) {
    in.read(reinterpret_cast<char*>(row.data()),std::streamsize(row.size()*sizeof(float)));
    expect_value(bool(in),"feature rows");
    std::array<float,kFeatures> us,them;
    std::copy(row.begin(),row.begin()+kFeatures,us.begin());
    std::copy(row.begin()+kRowCols,row.begin()+kRowCols+kFeatures,them.begin());
    const double r=c.d.r(us,them);
    out.write(reinterpret_cast<const char*>(&r),sizeof(r));
  }
  out.close();
  expect_value(bool(out),"r stream");
  std::cout<<"{\"stage\":\"rows\",\"pairs\":"<<pairs<<",\"model_fnv\":\""<<c.d.model.fingerprint<<"\"}"<<std::endl;
  return 0;
}

// Change rate and time on dev deals split 1 19250-19449: HV9-vs-HV9 game (both chooser), then at len/4, len/2,
// 3len/4 (even) or len/3, 2len/3 (odd) both players decide on the same seat; order alternates per decision.
struct GateRow { Side hv6,cand; int n=0,changed=0; };
int gate(const Parts& P,const Chooser4& ch,const Candidate& c) {
  const auto rows=parallel<GateRow>(200,[&](int i) {
    const int id=19250+i;
    const auto tape=cmatch(P,ch,P.hv6,P.hv6,1,id,0);
    const auto d=P.panel.deal(1,id);
    const auto pk=ch.pick(1,id);
    int8_t ranks[kSeats][kPiecesPerSeat];
    for (int s=0;s<kSeats;++s) {
      const int k=team_of(s)==0 ? s/2 : 2+s/2;
      std::copy(P.panel.rows[pk[k]].begin(),P.panel.rows[pk[k]].end(),ranks[s]);
    }
    // HV6 is deterministic: re-playing it from the same deal follows the tape to each decision ply
    State s;
    init_state(s,ranks,d.first,P.panel.cfg.rules);
    std::vector<Seat> seats;
    seats.reserve(kSeats);
    for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,Vis),false);
    std::vector<int> plies;
    const int len=tape.plies;
    if (i%2==0) plies={len/4,len/2,3*len/4}; else plies={len/3,2*len/3};
    GateRow r;
    size_t next=0;
    while (s.result==Result::Ongoing && next<plies.size()) {
      const int v=s.to_move;
      Move m;
      if (int(s.ply)==plies[next]) {
        const bool flip=(i+int(next))%2;
        do1::Choice x,y;
        const auto ask_hv6=[&]{ r.hv6.play([&]{ x=P.hv6.choose(seats[v]); return x; }); };
        const auto ask_cand=[&]{ r.cand.play([&]{ y=c.choose(seats[v]); return y; }); };
        if (flip) { ask_cand(); ask_hv6(); } else { ask_hv6(); ask_cand(); }
        r.changed+=!(x.move==y.move); ++r.n; ++next;
        m=x.move;
      } else m=P.hv6.choose(seats[v]).move;
      const auto e=step(s,m,P.panel.cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,Vis),e.move,e.outcome,P.fp.policy);
    }
    return r;
  });
  Side a,b;
  int n=0,changed=0;
  for (const auto& r:rows) { a.add(r.hv6); b.add(r.cand); n+=r.n; changed+=r.changed; }
  const double rate=double(changed)/n;
  double ss=0;
  for (const auto& r:rows) ss+=std::pow(double(r.changed)/r.n-rate,2);
  std::cout<<std::setprecision(8)<<"{\"stage\":\"gate\",\"decisions\":"<<n<<",\"changed\":"<<changed<<",\"rate\":"<<rate
    <<",\"se\":"<<std::sqrt(ss/(rows.size()-1)/rows.size())<<",\"ms_ratio\":"<<b.ms/a.ms<<",\"nodes_ratio\":"
    <<double(b.nodes)/a.nodes<<",\"model_fnv\":\""<<c.d.model.fingerprint<<"\",\"k\":"<<c.d.k<<",\"cap\":"<<c.opt.cap<<",\"hv6\":";
  a.emit(); std::cout<<",\"cand\":"; b.emit(); std::cout<<"}"<<std::endl;
  return 0;
}

int swapped(const Parts& P,const Candidate& c,int i) {  // = tests/b5do/arena.cpp swapped(), candidate player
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
  const auto u=c.choose(x),w=c.choose(y),z=c.choose(x);
  expect_value(identical(u,w) && identical(u,z) && is_legal(a,u.move) && is_legal(b,w.move),"isolation or repeat");
  return int(hits>0);
}
int visible(const Parts& P,const Candidate& c,int i) {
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
  const auto p=c.choose(Seat(x,false)),q=c.choose(Seat(y,false));
  return int(!(p.move==q.move));
}
int check(const Parts& P,const Chooser4& ch,const Candidate& c) {
  const auto s=parallel<int>(48,[&](int i){return swapped(P,c,i);});
  const auto v=parallel<int>(32,[&](int i){return visible(P,c,i);});
  const int hits=std::accumulate(s.begin(),s.end(),0),control=std::accumulate(v.begin(),v.end(),0);
  std::set<int> used;
  for (int split=1;split<3;++split) for (int pair=0;pair<20000;++pair) {
    const auto x=ch.pick(split,pair),y=ch.pick(split,pair);
    expect_value(x==y,"chooser repeat");
    for (int k=0;k<4;++k) { for (int j=0;j<k;++j) expect_value(x[j]!=x[k],"rows not distinct"); used.insert(x[k]); }
  }
  const auto g=parallel<Game>(32,[&](int i){return cmatch(P,ch,P.hv6,P.hv6,1,19250+i/2,i%2);});
  int same=0;
  for (int p=0;p<16;++p) {
    const auto& x=g[2*p];
    const auto& y=g[2*p+1];
    same+=x.moves_hash==y.moves_hash && x.result==y.result && x.plies==y.plies && x.units+y.units==2;
  }
  std::cout<<"{\"stage\":\"check\",\"isolation\":48,\"contacts\":"<<hits<<",\"visible\":32,\"visible_changed\":"<<control
    <<",\"rows_used\":"<<used.size()<<",\"chosen_fnv\":\""<<ch.hash<<"\",\"mirror_pairs\":16,\"mirror_identical\":"<<same
    <<"}"<<std::endl;
  expect_value(hits>0 && control>0 && same==16 && used.size()==89,"checks");
  return 0;
}

bool registered(int split,int start,int pairs) {  // ops/deals.json N9
  if (split==2) return start==10450 && pairs==450;
  return split==1 && pairs==150 && (start==18800 || start==18950 || start==19100);
}

int run(int argc,char** argv) {
  refuse_environment();
  expect_value(argc>=3,"stage b3 ...");
  const std::string stage=argv[1];
  const Parts P(argv[2]);
  if (stage=="hookparity" && argc==3) return hookparity(P);
  if (stage=="rows" && argc==10) {
    const Candidate c(P,argv[3],argv[4][0],std::stod(argv[5]),std::stod(argv[6]),100,Cap);
    return rows(c,argv[7],std::stoi(argv[8]),argv[9]);
  }
  expect_value(argc>=10,"chosen name form a b k_centi cap");
  const Chooser4 ch(P.panel,argv[3]);
  const Candidate c(P,argv[4],argv[5][0],std::stod(argv[6]),std::stod(argv[7]),std::stoi(argv[8]),std::stoi(argv[9]));
  if (stage=="gate" && argc==10) return gate(P,ch,c);
  if (stage=="check" && argc==10) return check(P,ch,c);
  if (stage=="rvself" && argc==14) {  // HV10 vs HV10 review games on dev deals (no scored games), v2 records
    const int split=std::stoi(argv[10]),start=std::stoi(argv[11]),count=std::stoi(argv[12]);
    const std::string dir=argv[13];
    expect_value(split==1 && start>=19250 && start+count<=19450,"N9 dev range only");
    const auto games=parallel<Game>(count,[&](int i){return cmatch(P,ch,c,c,split,start+i,0);});
    for (int i=0;i<count;++i) {
      const auto& g=games[i];
      const auto file="data/derived/fw1/"+dir+"/g-"+std::to_string(start+i)+".bin";
      std::filesystem::create_directories(std::filesystem::path(file).parent_path());
      expect_value(!std::filesystem::exists(file),"no overwrite");
      std::ofstream out(file,std::ios::binary);
      const int h[15]={2,0,split,start+i,g.result,1,g.ids[0],g.ids[1],g.ids[2],g.ids[3],0,0,0,0,0};
      out.write(reinterpret_cast<const char*>(h),sizeof(h));
      out.write(reinterpret_cast<const char*>(g.moves.data()),std::streamsize(g.moves.size()*sizeof(Move)));
      std::cout<<"{\"index\":"<<start+i<<",\"result\":"<<g.result<<",\"plies\":"<<g.plies<<"}"<<std::endl;
    }
    return 0;
  }
  if (stage=="repro" && argc==13) {  // reproduce already-played registered games (no new scored games)
    const int split=std::stoi(argv[10]),start=std::stoi(argv[11]),pairs=std::stoi(argv[12]);
    expect_value(split==2 && start==10450 && pairs<=32,"reproduction of the played confirm block only");
    const auto games=parallel<Game>(2*pairs,[&](int i){return cmatch(P,ch,c,P.hv6,split,start+i/2,i%2);});
    for (int i=0;i<2*pairs;++i) std::cout<<"{\"pair\":"<<start+i/2<<",\"swap\":"<<i%2<<",\"result\":"
      <<games[i].result<<",\"moves_fnv\":\""<<games[i].moves_hash<<"\"}\n";
    return 0;
  }
  expect_value(stage=="play" && argc==13,"unknown stage or arguments");
  const int split=std::stoi(argv[10]),start=std::stoi(argv[11]),pairs=std::stoi(argv[12]);
  expect_value(registered(split,start,pairs),"unregistered comparison");
  const auto games=parallel<Game>(2*pairs,[&](int i){return cmatch(P,ch,c,P.hv6,split,start+i/2,i%2);});
  for (int i=0;i<2*pairs;++i) {
    const auto& g=games[i];
    std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<start+i/2<<",\"swap\":"<<i%2
      <<",\"mode\":\"chosen_both\",\"opponent\":\"hv9\",\"result\":"<<g.result<<",\"units\":"<<g.units<<",\"plies\":"
      <<g.plies<<",\"rows\":["<<g.ids[0]<<','<<g.ids[1]<<','<<g.ids[2]<<','<<g.ids[3]<<"],\"moves_fnv\":\""
      <<g.moves_hash<<"\",\"a\":";
    g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
