// C1w arena. HV5 (B7 a01vote root belief + cap B7_SEARCH_CAP) with the HV2
// flag-risk leaf term replaced by the C1w direct-win term (tests/c1w/direct.h,
// registered constants in registered.h); env JB=1 adds JB's in-tree rank
// conservation (tests/jb). Opponent HV5 = verbatim WithTerm in this binary.
// Referee side: only aggregates leave this program (no layouts, no ranks).
// Stages: rows <rows.f32> <pairs> <out.f64> | parity | gate | isolation |
//         play <split> <start> <pairs> hv5 | capgate <cap>... | cchecks <chosen> |
//         cplay <chosen> 2 9500 450 hv7   (all with hv3-model net first)
#include "../b7/fie/arena_checks.h"
#include "../hv2/search.h"
#include "search.h"
#include "registered.h"
#include <cstdlib>
#include <set>

#ifndef B7_SEARCH_CAP
#error "B7_SEARCH_CAP is a compile argument"
#endif

namespace b7 {
// Verbatim from tests/b7/fie/term.cpp: the HV5 champion player.
struct WithTerm : Candidate {
  hv::Options options;
  hv2::Value term{"v1-1-gbdt",.01*3022};
  WithTerm(const FrozenParts& p,const Belief3& c,const Native& n)
    : Candidate{p,c,n},options(p.policy.options) {
    expect_value(p.dark && options.cap==1930 && options.depth==8 && options.width==2 &&
                 options.roots==18 && p.policy.cfg.nodes==65536,"full search profile");
    static_assert(B7_SEARCH_CAP>=100 && B7_SEARCH_CAP<5000);
    options.cap=B7_SEARCH_CAP;
    expect_value(term.type==1 && term.fingerprint==4661974933284045632ull,"not the HV2 four-dark value");
  }
  do1::Choice choose(const View& v) const {
    Position p;
    root(v,p);
    int s=v.history.view.viewer;
    expect_value(s==v.history.view.turn,"personal decision required");
    hv2::Search search{fp.policy.cfg,options,s,team_of(s),true,&term};
    return search.choose(p);
  }
};

// HV5 with the C1w search copy: direct term on/off, JB conservation on/off.
struct C1w : WithTerm {
  c1w::Direct direct;
  bool jb;
  C1w(const FrozenParts& p,const Belief3& c,const Native& n,bool conserve)
    : WithTerm(p,c,n),direct(reg::kModel,reg::kForm,reg::kA,reg::kB,reg::kKCenti),jb(conserve) {
    expect_value(direct.model.fingerprint==reg::kFingerprint,"not the registered C1w model");
  }
  struct Out { do1::Choice x; long long conserved=0,tilts=0; };
  Out run(const View& v,bool use_direct,bool conserve,int cap=0) const {
    Position p;
    root(v,p);
    int s=v.history.view.viewer;
    expect_value(s==v.history.view.turn,"personal decision required");
    hv::Options opt=options;
    if (cap) opt.cap=cap;
    c1w::Search search{fp.policy.cfg,opt,s,team_of(s),true,&term};
    search.conserve=conserve;
    if (use_direct) search.direct=&direct;
    Out o;
    o.x=search.choose(p);
    o.conserved=search.conserved; o.tilts=search.tilts;
    return o;
  }
  do1::Choice choose(const View& v) const { return run(v,true,jb).x; }
};

inline bool env_jb() {
#pragma warning(suppress: 4996)
  const char* e=std::getenv("JB");
  expect_value(!e || std::string(e)=="1" || std::string(e)=="0","JB must be unset, 0 or 1");
  return e && std::string(e)=="1";
}

// ---------------------------------------------------------------- C++ r on stored feature rows
inline int rows(const C1w& a,const std::string& src,int pairs,const std::string& dst) {
  constexpr int kCols=hv2::kFeatures+6;
  std::ifstream in(src,std::ios::binary);
  std::ofstream out(dst,std::ios::binary);
  std::vector<float> row(2*kCols);
  for (int i=0;i<pairs;++i) {
    in.read(reinterpret_cast<char*>(row.data()),std::streamsize(row.size()*sizeof(float)));
    expect_value(bool(in),"feature rows");
    std::array<float,hv2::kFeatures> us,them;
    std::copy(row.begin(),row.begin()+hv2::kFeatures,us.begin());
    std::copy(row.begin()+kCols,row.begin()+kCols+hv2::kFeatures,them.begin());
    const double r=a.direct.r(us,them);
    out.write(reinterpret_cast<const char*>(&r),sizeof(r));
  }
  out.close();
  expect_value(bool(out),"r stream");
  std::cout<<"{\"stage\":\"rows\",\"pairs\":"<<pairs<<",\"model_fnv\":\""<<a.direct.model.fingerprint<<"\"}"<<std::endl;
  return 0;
}

// ---------------------------------------------------------------- search parity (JB's parity, C1w copy)
struct Par { long long nodes=0; int changed=0,n=0; };
inline int parity(const Panel& panel,const C1w& a) {
  const auto act=parallel<Par>(64,[&](int i) {
    Replay g(panel,a.fp.policy,2400+i);
    Par p;
    for (int k=0;k<4;++k) {
      const int ply=(2*k+1)*int(g.tape.moves.size())/8;
      const auto& v=g.seek(ply);
      const auto x=a.WithTerm::choose(v);
      const auto y=a.run(v,false,false);
      expect_value(identical(x,y.x) && y.conserved==0 && y.tilts==0,"C1w search copy differs from HV5");
      p.nodes+=x.nodes; p.changed+=!(x.move==g.tape.moves[ply]); ++p.n;
    }
    return p;
  });
  const auto more=parallel<Par>(150,[&](int i) {
    Replay g(panel,a.fp.policy,2650+i);
    Par p;
    for (int k=0;k<3;++k) {
      const auto& v=g.seek((2*k+1)*int(g.tape.moves.size())/6);
      const auto x=a.WithTerm::choose(v);
      const auto y=a.run(v,false,false);
      expect_value(identical(x,y.x),"C1w search copy differs from HV5");
      p.nodes+=x.nodes; ++p.n;
    }
    return p;
  });
  Par s,t;
  for (const auto& p:act) { s.nodes+=p.nodes; s.changed+=p.changed; s.n+=p.n; }
  for (const auto& p:more) { t.nodes+=p.nodes; t.n+=p.n; }
  const bool champion=s.n==256 && s.nodes==401858 && s.changed==104;
  std::cout<<"{\"stage\":\"parity\",\"activation_decisions\":"<<s.n<<",\"hv5_nodes\":"<<s.nodes
    <<",\"expected_nodes\":401858,\"changed_vs_tape\":"<<s.changed<<",\"expected_changed\":104,\"champion_match\":"
    <<(champion ? "true" : "false")<<",\"extra_decisions\":"<<t.n<<",\"extra_identical\":"<<t.n
    <<",\"extra_nodes\":"<<t.nodes<<"}"<<std::endl;
  expect_value(champion,"champion fingerprint mismatch");
  return 0;
}

// ---------------------------------------------------------------- manipulation / timing gate
// 500 decisions from HV5 self-play on dev deals split 1 17400-17599 (no scored games):
// even deals at len/4, len/2, 3len/4; odd deals at len/3, 2len/3.
constexpr int kDevFirst=17400,kDevGames=200;
struct GateRow { Side hv5,c1w,both; int n=0,changed[2]{},layout[2][3]{{-1,-1,-1},{-1,-1,-1}}; double dv[2]{}; long long tilts=0; };
inline int gate(const Panel& panel,const C1w& a) {
  const auto rows=parallel<GateRow>(kDevGames,[&](int i) {
    const int id=kDevFirst+i;
    const auto d=panel.deal(1,id);
    const auto& rules=panel.cfg.rules;
    std::vector<Move> tape;
    {
      State s;
      init_state(s,d.ranks,d.first,rules);
      std::vector<View> seats;
      seats.reserve(4);
      for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
      while (s.result==Result::Ongoing) {
        const auto m=a.WithTerm::choose(seats[s.to_move]).move;
        expect_value(is_legal(s,m),"illegal self-play move");
        tape.push_back(m);
        const auto e=step(s,m,rules);
        for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
      }
    }
    std::vector<int> plies;
    const int len=int(tape.size());
    if (i%2==0) plies={len/4,len/2,3*len/4}; else plies={len/3,2*len/3};
    State s;
    init_state(s,d.ranks,d.first,rules);
    std::vector<View> seats;
    seats.reserve(4);
    for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
    GateRow r;
    for (int t:plies) {
      while (int(s.ply)<t) {
        const auto m=tape[s.ply];
        const auto e=step(s,m,rules);
        for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
      }
      expect_value(s.result==Result::Ongoing,"decision in a finished game");
      const auto& v=seats[s.to_move];
      do1::Choice x,y,z;
      long long tilts=0;
      const auto f0=[&]{ x=a.WithTerm::choose(v); return x; };
      const auto f1=[&]{ y=a.run(v,true,false).x; return y; };
      const auto f2=[&]{ const auto o=a.run(v,true,true); tilts=o.tilts; z=o.x; return z; };
      const int rot=(i+r.n)%3;
      for (int k=0;k<3;++k) {
        const int w=(rot+k)%3;
        if (w==0) r.hv5.play(f0); else if (w==1) r.c1w.play(f1); else r.both.play(f2);
      }
      expect_value(is_legal(s,y.move) && is_legal(s,z.move),"gate legality");
      r.tilts+=tilts;
      const int viewer=v.history.view.viewer;
      for (int c=0;c<2;++c) {
        const auto& q=c ? z : y;
        r.dv[c]+=std::abs(q.value-x.value);
        if (!(q.move==x.move)) { r.layout[c][r.changed[c]]=d.indices[viewer]; ++r.changed[c]; }
      }
      ++r.n;
    }
    return r;
  });
  Side hv5,c1,both;
  int n=0,changed[2]{},games[2]{};
  double dv[2]{};
  long long tilts=0;
  std::set<int> layouts[2];
  for (const auto& r:rows) {
    hv5.add(r.hv5); c1.add(r.c1w); both.add(r.both); n+=r.n; tilts+=r.tilts;
    for (int c=0;c<2;++c) {
      changed[c]+=r.changed[c]; games[c]+=r.changed[c]>0; dv[c]+=r.dv[c];
      for (int j=0;j<r.changed[c];++j) layouts[c].insert(r.layout[c][j]);
    }
  }
  std::cout<<std::setprecision(8)<<"{\"stage\":\"gate\",\"decisions\":"<<n<<",\"games\":"<<rows.size()
    <<",\"model_fnv\":\""<<a.direct.model.fingerprint<<"\",\"k_centi\":"<<reg::kKCenti<<",\"form\":\""<<reg::kForm<<"\"";
  const char* name[2]={"c1w","c1w_jb"};
  for (int c=0;c<2;++c) {
    const double rate=double(changed[c])/n;
    double ss=0;
    for (const auto& r:rows) ss+=std::pow(double(r.changed[c])/r.n-rate,2);
    const auto& side=c ? both : c1;
    std::cout<<",\""<<name[c]<<"\":{\"changed\":"<<changed[c]<<",\"rate\":"<<rate
      <<",\"se_by_game\":"<<std::sqrt(ss/(rows.size()-1)/rows.size())<<",\"games_changed\":"<<games[c]
      <<",\"distinct_viewer_layouts_changed\":"<<layouts[c].size()<<",\"mean_abs_value_change\":"<<dv[c]/n
      <<",\"ms_ratio\":"<<side.ms/hv5.ms<<",\"nodes_ratio\":"<<double(side.nodes)/hv5.nodes<<",\"side\":";
    side.emit(); std::cout<<"}";
  }
  std::cout<<",\"hv5\":"; hv5.emit();
  std::cout<<",\"tilts_per_decision_jb\":"<<double(tilts)/n<<",\"fallbacks\":"<<fallbacks<<"}"<<std::endl;
  return 0;
}

// ---------------------------------------------------------------- time-matched C1w+JB cap scan
// Same 500 dev decisions as gate (split 1 17400-17599, same plies). Players: HV5 (cap 1496), C1w alone
// (cap 1496), C1w+JB at each listed cap; call order rotated per decision. Reports ms and nodes ratios
// vs HV5 and move-change rates vs C1w alone and vs HV5. No scored games.
constexpr int kMaxCaps=12;
struct CapRow { Side s[kMaxCaps+2]; int n=0,vs_c1w[kMaxCaps]{},vs_hv5[kMaxCaps+1]{}; };
inline int capgate(const Panel& panel,const C1w& a,const std::vector<int>& caps) {
  const int k=int(caps.size()),players=k+2;
  expect_value(k>=1 && k<=kMaxCaps,"1-12 caps");
  for (int c:caps) expect_value(c>=100 && c<=1496,"cap range");
  const auto rows=parallel<CapRow>(kDevGames,[&](int i) {
    const int id=kDevFirst+i;
    const auto d=panel.deal(1,id);
    const auto& rules=panel.cfg.rules;
    std::vector<Move> tape;
    {
      State s;
      init_state(s,d.ranks,d.first,rules);
      std::vector<View> seats;
      seats.reserve(4);
      for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
      while (s.result==Result::Ongoing) {
        const auto m=a.WithTerm::choose(seats[s.to_move]).move;
        expect_value(is_legal(s,m),"illegal self-play move");
        tape.push_back(m);
        const auto e=step(s,m,rules);
        for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
      }
    }
    std::vector<int> plies;
    const int len=int(tape.size());
    if (i%2==0) plies={len/4,len/2,3*len/4}; else plies={len/3,2*len/3};
    State s;
    init_state(s,d.ranks,d.first,rules);
    std::vector<View> seats;
    seats.reserve(4);
    for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
    CapRow r;
    for (int t:plies) {
      while (int(s.ply)<t) {
        const auto m=tape[s.ply];
        const auto e=step(s,m,rules);
        for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
      }
      expect_value(s.result==Result::Ongoing,"decision in a finished game");
      const auto& v=seats[s.to_move];
      std::vector<do1::Choice> x(players);
      const int rot=(i+r.n)%players;
      for (int j=0;j<players;++j) {
        const int w=(rot+j)%players;
        r.s[w].play([&]{
          x[w]=w==0 ? a.WithTerm::choose(v) : w==1 ? a.run(v,true,false).x : a.run(v,true,true,caps[w-2]).x;
          return x[w];
        });
      }
      for (int w=1;w<players;++w) {
        expect_value(is_legal(s,x[w].move),"capgate legality");
        r.vs_hv5[w-1]+=!(x[w].move==x[0].move);
        if (w>=2) r.vs_c1w[w-2]+=!(x[w].move==x[1].move);
      }
      ++r.n;
    }
    return r;
  });
  Side tot[kMaxCaps+2];
  int n=0,vs_c1w[kMaxCaps]{},vs_hv5[kMaxCaps+1]{};
  for (const auto& r:rows) {
    n+=r.n;
    for (int w=0;w<players;++w) tot[w].add(r.s[w]);
    for (int w=0;w<=k;++w) vs_hv5[w]+=r.vs_hv5[w];
    for (int c=0;c<k;++c) vs_c1w[c]+=r.vs_c1w[c];
  }
  const auto se=[&](auto get,double rate) {
    double ss=0;
    for (const auto& r:rows) ss+=std::pow(double(get(r))/r.n-rate,2);
    return std::sqrt(ss/(rows.size()-1)/rows.size());
  };
  std::cout<<std::setprecision(8)<<"{\"stage\":\"capgate\",\"decisions\":"<<n<<",\"games\":"<<rows.size()
    <<",\"model_fnv\":\""<<a.direct.model.fingerprint<<"\",\"k_centi\":"<<reg::kKCenti
    <<",\"hv5\":"; tot[0].emit();
  std::cout<<",\"c1w\":{\"cap\":"<<a.options.cap<<",\"changed_vs_hv5\":"<<vs_hv5[0]<<",\"ms_ratio\":"<<tot[1].ms/tot[0].ms
    <<",\"nodes_ratio\":"<<double(tot[1].nodes)/tot[0].nodes<<",\"side\":"; tot[1].emit(); std::cout<<"},\"c1w_jb\":[";
  for (int c=0;c<k;++c) {
    const double rc=double(vs_c1w[c])/n;
    std::cout<<(c ? "," : "")<<"{\"cap\":"<<caps[c]<<",\"ms_ratio\":"<<tot[c+2].ms/tot[0].ms
      <<",\"nodes_ratio\":"<<double(tot[c+2].nodes)/tot[0].nodes<<",\"nodes_per_move\":"<<double(tot[c+2].nodes)/tot[c+2].moves
      <<",\"changed_vs_c1w\":"<<vs_c1w[c]<<",\"rate_vs_c1w\":"<<rc
      <<",\"se_vs_c1w\":"<<se([&](const CapRow& r){return r.vs_c1w[c];},rc)
      <<",\"changed_vs_hv5\":"<<vs_hv5[c+1]<<",\"side\":";
    tot[c+2].emit(); std::cout<<"}";
  }
  std::cout<<"],\"fallbacks\":"<<fallbacks<<"}"<<std::endl;
  return 0;
}

// ---------------------------------------------------------------- isolation (JB's P56 checks)
inline int swap_case(const Panel& panel,const C1w& player,int i) {
  const int viewer=i%4,first=(viewer+1)%4;
  Rng rng(mix_seed(panel.params.at("isolation").integer(),i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State a,b;
  init_state(a,ranks,first,panel.cfg.rules);
  for (int s=0;s<4;++s) {
    const bool change=i%3==0 ? s==(viewer^2) : i%3==1 ? team_of(s)!=team_of(viewer) : s!=viewer;
    if (!change) continue;
    generate_layout(ranks[s],rng);
  }
  init_state(b,ranks,first,panel.cfg.rules);
  const auto vis=mode(true);
  View x(observe(a,viewer,vis)),y(observe(b,viewer,vis));
  expect_value(same_observation(x.history.view,y.history.view),"initial mismatch");
  const int hits=common_prefix(a,b,x,y,player.fp.policy,viewer,vis,rng,1+4*(i%3));
  expect_value(a.to_move==viewer && same_observation(x.history.view,y.history.view) &&
    x.path.events==y.path.events && x.own==y.own,"public prefix mismatch");
  const auto u=player.choose(x),w=player.choose(y),z=player.choose(x);
  expect_value(identical(u,w) && identical(u,z) && is_legal(a,u.move) && is_legal(b,w.move),"isolation or repeat");
  return int(hits>0);
}
inline int visible_case(const Panel& panel,const C1w& a,int i) {
  const int viewer=i%4;
  Rng rng(mix_seed(panel.params.at("isolation").integer()+1,i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State s,t;
  init_state(s,ranks,viewer,panel.cfg.rules);
  generate_layout(ranks[viewer],rng);
  init_state(t,ranks,viewer,panel.cfg.rules);
  const auto x=observe(s,viewer,mode(true)),y=observe(t,viewer,mode(true));
  expect_value(!same_observation(x,y),"visible intervention missing");
  const auto p=a.choose(View(x)),q=a.choose(View(y));
  return int(!(p.move==q.move));
}
inline int isolation(const Panel& panel,const C1w& a) {
  const auto s=parallel<int>(48,[&](int i){return swap_case(panel,a,i);});
  const auto c=parallel<int>(32,[&](int i){return visible_case(panel,a,i);});
  const int hits=std::accumulate(s.begin(),s.end(),0),control=std::accumulate(c.begin(),c.end(),0);
  std::cout<<"{\"stage\":\"isolation\",\"jb\":"<<int(a.jb)<<",\"swaps\":48,\"identical\":48,\"repeat\":48,\"contacts\":"<<hits
           <<",\"visible\":32,\"visible_changed\":"<<control<<",\"fallbacks\":"<<fallbacks<<"}"<<std::endl;
  expect_value(hits>0 && control>0 && !fallbacks,"isolation controls");
  return 0;
}

// ---------------------------------------------------------------- games
struct Game {
  int result=0,units=0,plies=0;
  Side a,b;
  void emit(int split,int id,int swap,bool on) const {
    std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<id<<",\"swap\":"<<swap
      <<",\"opponent\":\"hv5\",\"jb\":"<<int(on)<<",\"result\":"<<result<<",\"units\":"<<units
      <<",\"plies\":"<<plies<<",\"fallbacks\":0,\"a\":";
    a.emit(); std::cout<<",\"b\":"; b.emit(); std::cout<<"}\n";
  }
};

inline Game match(const Panel& panel,const C1w& a,const WithTerm& b,int split,int index,int swap) {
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

// ---------------------------------------------------------------- HV7 protocol: B5-0 chooser layouts on BOTH teams
// Chosen list = build/b5/chosen.txt (89 split-0 rows, sha256 6afcd285..., checked as tests/b5/arena.cpp does).
// Per pair: four distinct rows from Rng(mix_seed(0xB5000001, split*1000003+pair)); rows 0,1 -> team 0 seats (0, 2),
// rows 2,3 -> team 1 seats (1, 3). Layouts belong to seats, not to programs: both games of a pair use the same four
// rows and the programs swap teams, so neither side's layouts depend on which program is the candidate. The first
// two rows are exactly B5-0's pick(split, pair) (HV7's draw for its own team).
constexpr uint64_t kChooserSeed=0xB5000001ull;
constexpr uint64_t kChosenHash=12713175468586884660ull;
struct Chooser4 {
  std::vector<int> list;
  Chooser4(const Panel& panel,const std::string& file) {
    std::ifstream in(file);
    for (int x;in>>x;) list.push_back(x);
    expect_value(in.eof() && list.size()==89 && fnv1a(list.data(),list.size()*sizeof(int))==kChosenHash,"chosen list");
    const auto& pool=panel.pools[0];
    for (int i:list) {
      expect_value(std::find(pool.begin(),pool.end(),i)!=pool.end(),"chosen layout outside split 0");
      int8_t row[kPiecesPerSeat];
      std::copy(panel.rows[i].begin(),panel.rows[i].end(),row);
      expect_value(valid_layout(row),"chosen layout rejected by the rules core");
    }
  }
  std::array<int,4> pick(int split,int pair) const {
    Rng rng(mix_seed(kChooserSeed,uint64_t(split)*1000003ull+uint64_t(pair)));
    const auto n=uint32_t(list.size());
    std::array<int,4> r{};
    for (int k=0;k<4;++k) {
      int x;
      do { x=list[rng.below(n)]; } while (std::find(r.begin(),r.begin()+k,x)!=r.begin()+k);
      r[k]=x;
    }
    return r;
  }
  // Verbatim logic of tests/b5/arena.cpp Chooser::pick (reproduction of HV7's draw).
  std::array<int,2> b5_pick(int split,int pair) const {
    Rng rng(mix_seed(kChooserSeed,uint64_t(split)*1000003ull+uint64_t(pair)));
    const auto n=uint32_t(list.size());
    const int a=list[rng.below(n)];
    int b;
    do { b=list[rng.below(n)]; } while (b==a);
    return {a,b};
  }
};

struct CGame : Game {
  std::array<int,4> ids{};
  uint64_t moves_hash=0xCBF29CE484222325ull;
  void emit2(int split,int id,int swap,const char* opp) const {
    std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<id<<",\"swap\":"<<swap
      <<",\"mode\":\"chosen_both\",\"opponent\":\""<<opp<<"\",\"result\":"<<result<<",\"units\":"<<units
      <<",\"plies\":"<<plies<<",\"rows\":["<<ids[0]<<','<<ids[1]<<','<<ids[2]<<','<<ids[3]<<"],\"moves_fnv\":\""
      <<moves_hash<<"\",\"fallbacks\":0,\"a\":";
    a.emit(); std::cout<<",\"b\":"; b.emit(); std::cout<<"}\n";
  }
};

// Candidate A on team `swap`, opponent B on the other team; layouts from the chooser by seat.
template<class A,class B>
inline CGame cmatch(const Panel& panel,const Chooser4& ch,const A& a,const B& b,int split,int index,int swap) {
  const auto d=panel.deal(split,index);
  const auto& rules=panel.cfg.rules;
  const auto c=ch.pick(split,index);
  int8_t ranks[kSeats][kPiecesPerSeat];
  CGame g;
  for (int s=0;s<kSeats;++s) {
    const int k=team_of(s)==0 ? s/2 : 2+s/2;
    const auto& row=panel.rows[c[k]];
    std::copy(row.begin(),row.end(),ranks[s]);
    g.ids[s]=c[k];
    expect_value(valid_layout(ranks[s]),"chosen layout rejected");
  }
  State s;
  init_state(s,ranks,d.first,rules);
  for (int v=0;v<kSeats;++v)
    expect_value(std::equal(ranks[v],ranks[v]+kPiecesPerSeat,s.rank_of+v*kPiecesPerSeat),"deployment not applied");
  std::vector<View> seats;
  seats.reserve(4);
  for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
  const auto ours=[&](int actor) {return team_of(actor)==swap;};
  while (s.result==Result::Ongoing) {
    const int v=s.to_move;
    const auto m=ours(v) ? g.a.play([&]{return a.choose(seats[v]);}) : g.b.play([&]{return b.choose(seats[v]);});
    expect_value(is_legal(s,m),"illegal match move");
    g.moves_hash=fnv1a(&m,sizeof(m),g.moves_hash);
    const auto e=step(s,m,rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
  }
  g.result=int(s.result); g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  expect_value(g.a.moves+g.b.moves==g.plies && g.result>0 && !fallbacks,"incomplete game");
  return g;
}

// Checks before any HV7-protocol game: draw reproduction vs B5-0, determinism, row coverage, and the
// HV5-vs-HV5 mirror (dev deals split 1 17400-17415, no scored games): swapped seatings must give the same game.
inline int cchecks(const Panel& panel,const C1w& a,const Chooser4& ch) {
  std::set<int> used;
  int picks=0;
  for (int split=1;split<3;++split) for (int pair=0;pair<20000;++pair) {
    const auto x=ch.pick(split,pair),y=ch.pick(split,pair);
    const auto b=ch.b5_pick(split,pair);
    expect_value(x==y && x[0]==b[0] && x[1]==b[1],"draw repeat or B5-0 reproduction");
    for (int k=0;k<4;++k) {
      for (int j=0;j<k;++j) expect_value(x[j]!=x[k],"rows not distinct");
      used.insert(x[k]);
    }
    ++picks;
  }
  const WithTerm& five=a;
  const auto g=parallel<CGame>(32,[&](int i){return cmatch(panel,ch,five,five,1,17400+i/2,i%2);});
  int same=0;
  for (int p=0;p<16;++p) {
    const auto& x=g[2*p];
    const auto& y=g[2*p+1];
    same+=x.moves_hash==y.moves_hash && x.result==y.result && x.plies==y.plies && x.ids==y.ids &&
          x.a.nodes==y.b.nodes && x.b.nodes==y.a.nodes && x.units+y.units==2;
  }
  std::cout<<"{\"stage\":\"cchecks\",\"picks\":"<<picks<<",\"b5_reproduced\":"<<picks<<",\"rows_used\":"<<used.size()
    <<",\"mirror_pairs\":16,\"mirror_identical\":"<<same<<",\"fallbacks\":"<<fallbacks<<"}"<<std::endl;
  expect_value(same==16 && used.size()==89,"mirror or coverage");
  return 0;
}

// Registered blocks (ops/deals.json C1w allocation).
inline bool registered(int split,int start,int pairs) {
  if (split==2) return start==9000 && pairs==450;
  return split==1 && pairs==150 && (start==16950 || start==17100 || start==17250);
}

int entry(int argc,char** argv) {
#ifndef B7_OBSERVE_CATCH
  throw std::runtime_error("require instrumented HV3 build");
#endif
  expect_value(argc>=4,"stage hv3-model net [...]");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const auto& opt=fp.policy.options;
  expect_value(fp.policy.variant=="long_dark" && opt.cap==1930 && opt.depth==8 && opt.width==2 &&
               opt.roots==18 && panel.cfg.nodes==65536 && fp.policy.shrink==1.1,"profile mismatch");
  const Belief3 champ(argv[2],0.);
  const Native net(argv[3]);
  const C1w a{fp,champ,net,env_jb()};
  expect_value(a.options.cap==1496,"HV5 cap");
  const std::string stage=argv[1];
  if (stage=="rows" && argc==7) return rows(a,argv[4],std::stoi(argv[5]),argv[6]);
  if (stage=="parity" && argc==4) return parity(panel,a);
  if (stage=="gate" && argc==4) return gate(panel,a);
  if (stage=="isolation" && argc==4) return isolation(panel,a);
  if (stage=="cchecks" && argc==5) return cchecks(panel,a,Chooser4(panel,argv[4]));
  if (stage=="cplay" && argc==9) {
    // HV7 protocol confirmation: C1w (JB must be off) vs HV5 = HV7 player, chooser layouts on both teams.
    const int split=std::stoi(argv[5]),start=std::stoi(argv[6]),pairs=std::stoi(argv[7]);
    expect_value(std::string(argv[8])=="hv7" && split==2 && start==9500 && pairs==450 && !a.jb,
                 "unregistered comparison");
    const Chooser4 ch(panel,argv[4]);
    const WithTerm& five=a;
    const auto games=parallel<CGame>(2*pairs,[&](int i){return cmatch(panel,ch,a,five,split,start+i/2,i%2);});
    for (int i=0;i<2*pairs;++i) games[i].emit2(split,start+i/2,i%2,"hv7");
    return 0;
  }
  if (stage=="capgate" && argc>=5) {
    std::vector<int> caps;
    for (int i=4;i<argc;++i) caps.push_back(std::stoi(argv[i]));
    return capgate(panel,a,caps);
  }
  if (stage=="play" && argc==8) {
    const int split=std::stoi(argv[4]),start=std::stoi(argv[5]),pairs=std::stoi(argv[6]);
    expect_value(std::string(argv[7])=="hv5" && registered(split,start,pairs),"unregistered comparison");
    const WithTerm b{fp,champ,net};
    const auto games=parallel<Game>(2*pairs,[&](int i){return match(panel,a,b,split,start+i/2,i%2);});
    for (int i=0;i<2*pairs;++i) games[i].emit(split,start+i/2,i%2,a.jb);
    return 0;
  }
  throw std::runtime_error("unknown stage or arguments");
}
} // namespace b7

int main(int argc,char** argv) {
  try { return b7::entry(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
