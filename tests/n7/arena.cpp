// N7' prototype harness (skeleton). Reuses the flywheel arena (HV8 = C1w player, chooser, layouts, checks)
// with its main renamed, so the HV8 player is the exact object the screens use. Same compile profile as HV8.
// Stages (hv3-model net first, then):
//   unit <config.json>    U0 plan off == HV8 and plan off + PAC-MP filter == HV11 (bit-identical choices); U1 truth swap and repeat identity with the
//                         plan on; U2 committed and spent work units by cap for HV8 and N7'; U3 conservation
//                         counters. Unit roots come from generated layouts and a shared public prefix; no games.
//   n71 <config.json>     N71 budget by phase on real j1 decisions (config key n71), HV8 vs N7' at three caps.
//   gate <config.json> <arm>   offline gate before games: arm (+ PAC-MP filter) vs HV11 on the same decisions.
//   match <config.json> <chosen> <arm> <split> <start> <pairs>   arm vs HV11 games on registered blocks.
// Experiment values come only from the config file; a missing key refuses to start.
#define main fw1_main
#include "../fw1/arena.cpp"
#undef main
#include "search.h"

namespace n7run {
using namespace b7;

struct Setup {
  n7::Plan plan;
  bool conserve=false;
  int seed=0,cases=0;
  std::vector<int> caps;
};

// arm "plan" = the skeleton plan (unit, n71); other names come from the config's "arms" object.
inline Setup load(const std::string& file,const std::string& arm="plan") {
  const auto j=parse_json(read_text(file));
  const auto& p=arm=="plan" ? j.at("plan") : j.at("arms").at(arm);
  const auto& u=j.at("unit");
  Setup s;
  s.plan.on=true;
  s.plan.keep_value=p.at("keep_value").integer();
  s.plan.keep_voi=p.at("keep_voi").integer();
  s.plan.own_ply=p.at("own_ply").integer();
  s.plan.widen_step=p.at("widen_step").integer();
  s.plan.widen_max=p.at("widen_max").integer();
  s.plan.opp_width=p.at("opp_width").integer();
  s.plan.phase_ply=p.at("phase_ply").integer();
  s.conserve=p.at("conserve").integer()!=0;
  s.seed=u.at("seed").integer();
  s.cases=u.at("cases").integer();
  for (const auto& c:u.at("caps").array) s.caps.push_back(c.integer());
  expect_value(s.plan.keep_value>=1 && s.plan.keep_voi>=0 && s.plan.keep_value+s.plan.keep_voi<=18 &&
               s.plan.own_ply>=1 && s.plan.own_ply<8 && s.plan.widen_step>=1 && s.plan.widen_max>=2 &&
               s.plan.widen_max<=16 && s.plan.opp_width>=0 && s.plan.opp_width<=2 && s.plan.phase_ply>=0 &&
               s.cases>=4 && !s.caps.empty(),"invalid n7 config");
  for (int c:s.caps) expect_value(c>=100 && c<=20000,"invalid cap");
  return s;
}

// HV11's root filter (tests/fw1/principles.h, PAC-MP = mask 5 with the flag exception; mask 5 never reads `last`).
inline Principles hv11_mask() { Principles pr; pr.mask=5; pr.flag_exception=true; return pr; }

struct Stats {
  int depth=0,laws=0,committed=0,passes=0,refreshed=0,shortlist=0,widest=0,aborted_done=-1,aborted_size=0;
  long long conserved=0,tilts=0;
  double ms=0;
  Move move{},partial{};
};

inline do1::Choice choose(const C1w& a,const View& v,const n7::Plan& plan,bool conserve,int cap,Stats& st,bool filter=false) {
  Position p;
  a.root(v,p);
  const int s=v.history.view.viewer;
  expect_value(s==v.history.view.turn,"personal decision required");
  hv::Options opt=a.options;
  if (cap) opt.cap=cap;
  n7::Search search{a.fp.policy.cfg,opt,s,team_of(s),true,&a.term};
  search.direct=&a.direct;
  search.conserve=conserve;
  search.plan=plan;
  if (filter) search.veto=[](const Position& q,const Move& m){ return violates(q,m,hv11_mask(),nullptr); };
  const auto start=Clock::now();
  const auto x=search.choose(p);
  st.ms=hv::ms(start);
  st.depth=x.depth; st.move=x.move; st.partial=search.partial_move;
  st.aborted_done=search.aborted_done; st.aborted_size=search.aborted_size;
  st.laws=search.laws; st.committed=search.committed; st.passes=search.passes; st.refreshed=search.refreshed;
  st.shortlist=search.shortlist; st.widest=search.widest; st.conserved=search.conserved; st.tilts=search.tilts;
  return x;
}


// HV11 itself: PSearch exactly as the PAC screens and archive/lab/hv11 play it.
inline do1::Choice hv11(const C1w& a,const View& v) {
  Position p;
  a.root(v,p);
  const int s=v.history.view.viewer;
  static const Principles pr=hv11_mask();
  PSearch search{{a.fp.policy.cfg,a.options,s,team_of(s),true,&a.term}};
  search.direct=&a.direct; search.pr=&pr; search.last=nullptr;
  return search.choose(p);
}

// HV8 itself with the cap overridden (no plan), with the committed-work count read from the same search copy.
inline do1::Choice hv8(const C1w& a,const View& v,int cap,Stats& st) { return choose(a,v,n7::Plan{},false,cap,st); }

struct Case {
  bool u0=false,u1=false;
  int contacts=0;
  std::vector<Stats> base,cand;
  Stats on;
};

// Two worlds that differ only in hidden pieces the viewer cannot see, advanced by the same public moves
// (tests/b7/fie/arena_checks.h swapped(), longer prefixes so own decisions arise deeper in the opening).
inline Case unit_case(const Panel& panel,const C1w& a,const Setup& cfg,int i) {
  const int viewer=i%4,first=(viewer+1)%4;
  Rng rng(mix_seed(cfg.seed,i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State x0,y0;
  init_state(x0,ranks,first,panel.cfg.rules);
  for (int s=0;s<4;++s) {
    const bool change=i%3==0 ? s==(viewer^2) : i%3==1 ? team_of(s)!=team_of(viewer) : s!=viewer;
    if (change) generate_layout(ranks[s],rng);
  }
  init_state(y0,ranks,first,panel.cfg.rules);
  const auto vis=mode(true);
  View x(observe(x0,viewer,vis)),y(observe(y0,viewer,vis));
  Case c;
  c.contacts=common_prefix(x0,y0,x,y,a.fp.policy,viewer,vis,rng,1+4*(i%4)+4*(i%2));
  expect_value(x0.to_move==viewer && same_observation(x.history.view,y.history.view) &&
               x.path.events==y.path.events && x.own==y.own,"public prefix mismatch");
  Position one,two;
  a.root(x,one); a.root(y,two);
  expect_value(one.p==two.p && one.pub==two.pub,"truth-dependent belief");
  // U0: plan off is HV8 (same object the screens play), bit for bit.
  Stats s0;
  c.u0=hv::identical(a.run(x),hv8(a,x,0,s0));
  Stats s0f;
  c.u0&=hv::identical(hv11(a,x),choose(a,x,n7::Plan{},false,0,s0f,true));  // plan off + filter == HV11
  // U1: plan on, same observation with swapped truth, and a repeat.
  Stats s1,s2,s3;
  const auto u=choose(a,x,cfg.plan,cfg.conserve,0,s1),w=choose(a,y,cfg.plan,cfg.conserve,0,s2),
             z=choose(a,x,cfg.plan,cfg.conserve,0,s3);
  c.u1=hv::identical(u,w) && hv::identical(u,z) && is_legal(x0,u.move) && is_legal(y0,w.move);
  c.on=s1;
  // U2: work units by cap.
  for (int cap:cfg.caps) {
    Stats b,n;
    hv8(a,x,cap,b);
    choose(a,x,cfg.plan,cfg.conserve,cap,n);
    c.base.push_back(b); c.cand.push_back(n);
  }
  return c;
}

inline int unit(const Panel& panel,const C1w& a,const std::string& file) {
  const auto cfg=load(file);
  std::vector<Case> rows;
  for (int i=0;i<cfg.cases;++i) rows.push_back(unit_case(panel,a,cfg,i));  // serial: unit runs take no CPU lock
  int u0=0,u1=0,contacts=0,monotone=0;
  long long conserved=0,tilts=0;
  for (const auto& r:rows) {
    u0+=r.u0; u1+=r.u1; contacts+=r.contacts>0;
    conserved+=r.on.conserved; tilts+=r.on.tilts;
    bool up=true;
    for (size_t k=1;k<r.cand.size();++k) up&=r.cand[k].committed>=r.cand[k-1].committed;
    monotone+=up;
  }
  const double n=double(rows.size());
  std::cout<<std::setprecision(6)<<"{\"stage\":\"unit\",\"cases\":"<<rows.size()<<",\"u0_identical\":"<<u0
           <<",\"u1_isolation_repeat\":"<<u1<<",\"cases_with_contact\":"<<contacts<<",\"u3_conserved\":"<<conserved
           <<",\"u3_tilts\":"<<tilts<<",\"u2_committed_monotone\":"<<monotone<<",\"by_cap\":[";
  for (size_t k=0;k<cfg.caps.size();++k) {
    double bl=0,bc=0,bm=0,bd=0,nl=0,nc=0,nm=0,np=0,nw=0,ns=0,nr=0,nd=0;
    for (const auto& r:rows) {
      bl+=r.base[k].laws; bc+=r.base[k].committed; bm+=r.base[k].ms; bd+=r.base[k].depth; nd+=r.cand[k].depth;
      nl+=r.cand[k].laws; nc+=r.cand[k].committed; nm+=r.cand[k].ms; np+=r.cand[k].passes;
      nw+=r.cand[k].widest; ns+=r.cand[k].shortlist; nr+=r.cand[k].refreshed;
    }
    std::cout<<(k ? "," : "")<<"{\"cap\":"<<cfg.caps[k]<<",\"hv8_spent\":"<<bl/n<<",\"hv8_committed\":"<<bc/n<<",\"hv8_depth\":"<<bd/n<<",\"n7_depth\":"<<nd/n
             <<",\"hv8_ms_per_unit\":"<<bm/std::max(1.,bl)<<",\"n7_spent\":"<<nl/n<<",\"n7_committed\":"<<nc/n
             <<",\"n7_ms_per_unit\":"<<nm/std::max(1.,nl)<<",\"n7_passes\":"<<np/n<<",\"n7_own_width\":"<<nw/n
             <<",\"n7_shortlist\":"<<ns/n<<",\"n7_refreshed\":"<<nr/n<<"}";
  }
  std::cout<<"]}"<<std::endl;
  const bool pass=u0==int(n) && u1==int(n) && contacts>0 && (!cfg.conserve || conserved>0);
  return pass ? 0 : 2;
}

// ---------------------------------------------------------------- N71 budget by phase (decisions only, no games)
// Real j1 positions: every game_step-th record, decisions at plies t with t % ply_stride == game % ply_stride. At
// each decision the mover's own View (as in play) goes to HV8 and N7' at every cap. Referee side only replays the
// record; aggregates leave, no rows.
struct Cell {
  double n=0,h_depth=0,h_waste=0,h_reach5=0,h_reach6=0,h_ms=0,h_partial_changed=0,h_aborted=0,h_done=0;
  double n_depth=0,n_waste=0,n_reach5=0,n_reach6=0,n_ms=0,n_passes=0,n_width=0,n_same=0,h_same_next=0;
  void add(const Cell& o) {
    double* x=&n; const double* y=&o.n;
    for (size_t i=0;i<sizeof(Cell)/sizeof(double);++i) x[i]+=y[i];
  }
};
constexpr int kCaps=3;
struct Phase { Cell c[4][kCaps]; int decisions=0,dropped=0; void add(const Phase& o) {
  for (int i=0;i<4;++i) for (int k=0;k<kCaps;++k) c[i][k].add(o.c[i][k]);
  decisions+=o.decisions; dropped+=o.dropped; } };

inline Phase phase_game(const Panel& panel,const C1w& a,const Setup& cfg,const Game& r,int game,int stride,bool filter) {
  const int ncaps=int(cfg.caps.size());
  Phase out;
  int8_t ranks[kSeats][kPiecesPerSeat];
  const auto d=panel.deal(r.split,r.index);
  for (int s=0;s<kSeats;++s) {
    if (r.ids[s]<0) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
    else std::copy(panel.rows[r.ids[s]].begin(),panel.rows[r.ids[s]].end(),ranks[s]);
  }
  State s;
  init_state(s,ranks,d.first,panel.cfg.rules);
  std::vector<View> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)));
  fallbacks=0;
  try {
    for (size_t t=0;t<r.moves.size();++t) {
      if (int(t)%stride==game%stride) {
        const int v=s.to_move;
        expect_value(seats[v].history.view.turn==v,"decision view");
        auto& row=out.c[phase_of(int(t))];
        Stats h[kCaps],n[kCaps];
        for (int k=0;k<ncaps;++k) {
          choose(a,seats[v],n7::Plan{},false,cfg.caps[k],h[k],filter);  // HV8, or HV11 with the filter
          choose(a,seats[v],cfg.plan,cfg.conserve,cfg.caps[k],n[k],filter);
        }
        for (int k=0;k<ncaps;++k) {
          auto& c=row[k];
          c.n+=1;
          c.h_depth+=h[k].depth; c.h_waste+=double(h[k].laws-h[k].committed)/std::max(1,h[k].laws);
          c.h_reach5+=h[k].depth>=cfg.plan.own_ply+1; c.h_reach6+=h[k].depth>=cfg.plan.own_ply+2; c.h_ms+=h[k].ms;
          c.h_aborted+=h[k].aborted_done>=0;
          c.h_done+=h[k].aborted_done>=0 ? double(h[k].aborted_done)/std::max(1,h[k].aborted_size) : 0.;
          c.h_partial_changed+=!(h[k].partial==h[k].move);
          c.n_depth+=n[k].depth; c.n_waste+=double(n[k].laws-n[k].committed)/std::max(1,n[k].laws);
          c.n_reach5+=n[k].depth>=cfg.plan.own_ply+1; c.n_reach6+=n[k].depth>=cfg.plan.own_ply+2; c.n_ms+=n[k].ms;
          c.n_passes+=n[k].passes; c.n_width+=n[k].widest; c.n_same+=n[k].move==h[k].move;
          c.h_same_next+=k+1<ncaps ? double(h[k].move==h[k+1].move) : 0.;
        }
        ++out.decisions;
      }
      const auto m=r.moves[t];
      const auto e=step(s,m,panel.cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
    }
  } catch (const std::exception&) {
    Phase none; none.dropped=1; fallbacks=0; return none;  // whole game dropped, counted
  }
  fallbacks=0;
  return out;
}

// n71: skeleton plan vs HV8 at unit.caps. gate: a named arm vs HV11 (both filtered) at gate_caps, same decisions.
inline int phase(const Panel& panel,const C1w& a,const std::string& file,const std::string& arm="plan",bool filter=false) {
  auto cfg=load(file,arm);
  const auto j=parse_json(read_text(file)).at("n71");
  const std::string dir=j.at("dir").str();
  const int begin=j.at("begin").integer(),end=j.at("end").integer(),step=j.at("game_step").integer(),
            stride=j.at("ply_stride").integer();
  if (filter) {
    cfg.caps.clear();
    for (const auto& c:j.at("gate_caps").array) cfg.caps.push_back(c.integer());
  }
  expect_value(!cfg.caps.empty() && int(cfg.caps.size())<=kCaps && begin<end && step>=1 && stride>=1,"invalid n71 config");
  std::vector<std::pair<int,std::string>> files;
  for (int i=begin;i<end;i+=step) if (std::filesystem::exists(Rec::path(dir,i))) files.push_back({i,Rec::path(dir,i)});
  const auto rows=parallel<Phase>(int(files.size()),[&](int i) {
    return phase_game(panel,a,cfg,read_game("fw1",files[i].second),files[i].first,stride,filter);
  });
  Phase all;
  for (const auto& r:rows) all.add(r);
  std::cout<<std::setprecision(5)<<"{\"stage\":\"n71\",\"games\":"<<files.size()<<",\"dropped\":"<<all.dropped
           <<",\"decisions\":"<<all.decisions<<",\"arm\":\""<<arm<<"\",\"base\":\""<<(filter ? "HV11" : "HV8")
           <<"\",\"phases\":[";
  const char* names[4]={"<40","40-99","100-179","180+"};
  for (int i=0;i<4;++i) for (int k=0;k<int(cfg.caps.size());++k) {
    const auto& c=all.c[i][k];
    const double n=std::max(1.,c.n);
    std::cout<<(i||k ? "," : "")<<"{\"phase\":\""<<names[i]<<"\",\"cap\":"<<cfg.caps[k]<<",\"n\":"<<c.n
      <<",\"hv8_depth\":"<<c.h_depth/n<<",\"hv8_waste\":"<<c.h_waste/n<<",\"hv8_reach_own_leaf\":"<<c.h_reach5/n
      <<",\"hv8_search_own\":"<<c.h_reach6/n<<",\"hv8_aborted\":"<<c.h_aborted/n<<",\"hv8_aborted_done_share\":"
      <<c.h_done/std::max(1.,c.h_aborted)<<",\"hv8_partial_change\":"<<c.h_partial_changed/n
      <<",\"hv8_same_as_next_cap\":"<<c.h_same_next/n<<",\"hv8_ms\":"<<c.h_ms/n
      <<",\"n7_depth\":"<<c.n_depth/n<<",\"n7_waste\":"<<c.n_waste/n<<",\"n7_reach_own_leaf\":"<<c.n_reach5/n
      <<",\"n7_search_own\":"<<c.n_reach6/n<<",\"n7_passes\":"<<c.n_passes/n<<",\"n7_own_width\":"<<c.n_width/n
      <<",\"n7_same_as_hv8\":"<<c.n_same/n<<",\"n7_ms\":"<<c.n_ms/n<<"}";
  }
  std::cout<<"]}"<<std::endl;
  return all.dropped*20>int(files.size()) ? 2 : 0;
}

// ---------------------------------------------------------------- N7a / N7b vs HV11 (tests/n7/prereg.json)
// Side a = the arm (its plan + HV11's PAC-MP root filter, HV11 cap); side b = HV11 (PSearch, mask 5). Layouts as the
// PAC screens (Chooser4 + library deals). Rows carry split, pair, swap, units and per-side time; no layouts.
struct MGame { int result=0,units=0,plies=0; long long passes=0,decisions=0; Side a,b; };
inline MGame match_game(const Panel& panel,const Chooser4& ch,const C1w& a,const Setup& cfg,int split,int index,int swap) {
  int8_t ranks[kSeats][kPiecesPerSeat];
  std::array<int,4> ids;
  int first=0;
  layout(panel,&ch,split,index,ranks,ids,first);
  State s;
  init_state(s,ranks,first,panel.cfg.rules);
  std::vector<View> seats;
  seats.reserve(4);
  for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
  MGame g;
  while (s.result==Result::Ongoing) {
    const int v=s.to_move;
    Move m;
    if (team_of(v)==swap) {
      m=g.a.play([&] {
        Stats st;
        const auto x=choose(a,seats[v],cfg.plan,cfg.conserve,0,st,true);
        g.passes+=st.passes; ++g.decisions;
        return x;
      });
    } else m=g.b.play([&]{ return hv11(a,seats[v]); });
    expect_value(is_legal(s,m),"illegal match move");
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
  }
  g.result=int(s.result); g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  return g;
}

inline int match(const Panel& panel,const C1w& a,const std::string& file,const std::string& chosen,const std::string& arm,
                 int split,int start,int pairs) {
  // Blocks registered by the trunk in ops/deals.json (2026-12-18).
  const bool scr=split==1 && pairs==150 && ((arm=="N7a" && (start==40000 || start==40150 || start==40300)) ||
                                            (arm=="N7b" && (start==40450 || start==40600 || start==40750)));
  const bool con=split==2 && pairs==450 && start==12250 && (arm=="N7a" || arm=="N7b");
  expect_value(scr || con,"N7 registered block");
  const auto cfg=load(file,arm);
  const Chooser4 ch(panel,chosen);
  const auto games=parallel<MGame>(2*pairs,[&](int i){ return match_game(panel,ch,a,cfg,split,start+i/2,i%2); });
  for (int i=0;i<2*pairs;++i) {
    const auto& g=games[i];
    std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<start+i/2<<",\"swap\":"<<i%2
      <<",\"arm\":\""<<arm<<"\",\"result\":"<<g.result<<",\"units\":"<<g.units<<",\"plies\":"<<g.plies
      <<",\"passes\":"<<g.passes<<",\"decisions\":"<<g.decisions<<",\"a\":"; g.a.emit(); std::cout<<",\"b\":"; g.b.emit();
    std::cout<<"}\n";
  }
  return 0;
}

inline int entry(int argc,char** argv) {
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
  const C1w a{fp,champ,net};
  expect_value(a.options.cap==1496,"HV5 cap");
  const std::string stage=argv[1];
  if (stage=="unit" && argc==5) return unit(panel,a,argv[4]);
  if (stage=="n71" && argc==5) return phase(panel,a,argv[4]);
  if (stage=="gate" && argc==6) return phase(panel,a,argv[4],argv[5],true);
  if (stage=="match" && argc==10)  // match <config> <chosen> <arm> <split> <start> <pairs>
    return match(panel,a,argv[4],argv[5],argv[6],std::stoi(argv[7]),std::stoi(argv[8]),std::stoi(argv[9]));
  throw std::runtime_error("unknown stage or arguments");
}
} // namespace n7run

int main(int argc,char** argv) {
  try { return n7run::entry(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
