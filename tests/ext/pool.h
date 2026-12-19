#pragma once
// EXT1a frozen opponent pool and unseen-layout yardstick (docs/BACKLOG.md EXT1a). Included by tests/fw1/arena.cpp
// after principles.h (needs C1w, Chooser4, layout(), PSearch, Principles, Side, parallel, common_prefix).
// Every player decides from its own seat View only (red line 5): the Position comes from C1w::root(View), and the
// E5/E6 root bonuses read only that Position (own ranks, own belief rows) and the View's public event trace
// (View::path: moves and collision outcomes everyone sees). The referee alone chooses layouts (E5's forward bombs).
//   E1 HV11 = C1w + PSearch mask 5, flag_exception (exactly the `pac` stage player)
//   E2 HV8  = C1w
//   E3 HV3  = hv3::Hv3 (the HV3 player, as built by tests/b7/fie/arena.cpp)
//   E4 cautious marshal-holder = E1 with hold_ply from config (covers the whole game)
//   E5 bomb-bait exploiter = HV8 + root bonus for bomb moves next to / toward a public collision winner; its own
//      layouts are library rows with both bombs in the second row (front two rows; bombs may not stand in row 0)
//   E6 small-piece prober = HV8 + root bonus for engineer/platoon/company attacks on hidden enemy pieces that stand
//      next to (road) one of its own uncommitted big pieces (rank >= big_min_rank, no collision yet)
// Experiment values come only from tests/ext/config.json; a missing key throws before any game ("refuses to start").
namespace b7::ext {

struct Config {
  int e4_hold_ply=0;
  int e5_adj_centi=0,e5_toward_centi=0,e5_radius=0,e5_seed=0;
  int e6_probe_centi=0,e6_big_min_rank=0;
  uint64_t hash=0;
  static Config load(const std::string& file) {
    const auto text=read_text(file);
    const auto j=parse_json(text);
    Config c;
    c.e4_hold_ply=j.at("e4").at("hold_ply").integer();
    const auto& e5=j.at("e5");
    c.e5_adj_centi=e5.at("bomb_adjacent_centi").integer();
    c.e5_toward_centi=e5.at("bomb_toward_centi").integer();
    c.e5_radius=e5.at("toward_radius").integer();
    c.e5_seed=e5.at("layout_seed").integer();
    const auto& e6=j.at("e6");
    c.e6_probe_centi=e6.at("probe_centi").integer();
    c.e6_big_min_rank=e6.at("big_min_rank").integer();
    expect_value(c.e4_hold_ply>=300 && c.e5_adj_centi>=0 && c.e5_toward_centi>=0 && c.e5_radius>=1 &&
                 c.e6_probe_centi>=0 && c.e6_big_min_rank>=Brigade && c.e6_big_min_rank<=Marshal,"EXT1a config range");
    c.hash=fnv1a(text.data(),text.size());
    return c;
  }
};

// Public facts from the seat's own event trace: enemy collision winners that have moved (so not mines) and still
// stand, and own tokens that have been in any collision.
struct Public {
  std::vector<int> winners;               // nodes
  std::array<bool,kPieces> engaged{};     // by token id
};
inline Public public_facts(const View& v) {
  Public f;
  const int me=v.history.view.viewer;
  std::array<bool,kPieces> won{};
  for (const auto& e:v.path.events) {
    if (e[1]<0) continue;
    f.engaged[e[0]]=f.engaged[e[1]]=true;
    const auto o=Outcome(e[4]);
    if (o==Outcome::AttackerWins) won[e[0]]=true;
    if (o==Outcome::DefenderWins) won[e[1]]=true;
  }
  for (int t=0;t<kPieces;++t)
    if (won[t] && v.path.node[t]>=0 && v.path.moved[t]>0 && team_of(t/K)!=team_of(me)) f.winners.push_back(v.path.node[t]);
  return f;
}

struct Bonus { int adj_centi=0,toward_centi=0,radius=0,probe_centi=0,big_min=Marshal+1; };

inline double bonus_of(const Position& root,const View& v,const Public& f,const Bonus& b,const Move& m) {
  const int r=certain_rank(root.at(m.from));
  const auto& dist=v5::detail::move_dist();
  double x=0;
  if (r==Bomb && (b.adj_centi || b.toward_centi)) {
    for (int w:f.winners) {
      const int d1=dist.piece[m.to][w],d0=dist.piece[m.from][w];
      if (d1<=1) x=std::max(x,.01*b.adj_centi);
      else if (d1<d0 && d0<=b.radius) x=std::max(x,.01*b.toward_centi);
    }
  }
  const int tgt=root.board.seat_at[m.to],me=v.history.view.viewer;
  if (b.probe_centi && (r==Engineer || r==Platoon || r==Company) && tgt>=0 && team_of(tgt)!=team_of(me) &&
      certain_rank(root.at(m.to))<0) {
    for (int n:Board::get().road(m.to)) {
      if (root.board.seat_at[n]!=me) continue;
      const int big=certain_rank(root.at(n)),tok=v.path.at[n];
      if (big>=b.big_min && tok>=0 && !f.engaged[tok]) { x=std::max(x,.01*b.probe_centi); break; }
    }
  }
  return x;
}

// c1w::Search::choose (as PSearch, no filter) with a per-action bonus added to every root score of that action.
// With all bonuses 0 it is the C1w search (checked in stage extiso).
struct BSearch : c1w::Search {
  const View* view=nullptr;
  const Bonus* bonus=nullptr;
  int boosted=0;          // root actions with a positive bonus
  bool picked=false;      // the chosen action had a positive bonus
  do1::Choice choose(const Position& root) {
    first_ply=root.board.ply;
    struct Cand { do1::Action action; double quick,score,extra; size_t path; };
    std::vector<Cand> top;
    std::vector<std::vector<hv::Forecast>> memory;
    final_iteration=opt.depth==2;
    const auto facts=public_facts(*view);
    for (auto a:do1::actions(root,false,cfg)) {
      const double extra=bonus_of(root,*view,facts,*bonus,a.move);
      boosted+=extra>0;
      const auto score=root_score(root,a,2,memory.emplace_back())+extra;
      top.push_back({a,score,score,extra,memory.size()-1});
    }
    expect_value(!top.empty(),"empty known root");
    const int count=std::min(opt.roots,int(top.size()));
    std::stable_sort(top.begin(),top.end(),[](const auto& a,const auto& b){ return a.quick>b.quick; });
    top.resize(count);
    int complete=2;
    limit=true;
    for (int depth=3;depth<=opt.depth;++depth) {
      final_iteration=depth==opt.depth;
      auto update=top;
      try {
        for (auto& c:update) {
          const double score=root_score(root,c.action,depth,memory[c.path])+c.extra;
          c.score=opt.blend*score+(1.-opt.blend)*c.score;
        }
      } catch (const v5::detail::OutOfNodes&) { break; }
      top.swap(update); complete=depth;
      if (opt.reduce && depth<opt.depth && top.size()>2) {
        std::stable_sort(top.begin(),top.end(),[](const auto& a,const auto& b){ return a.score>b.score; });
        top.resize(std::max(2,(int(top.size())*(100-opt.reduce)+50)/100));
      }
    }
    const auto it=std::max_element(top.begin(),top.end(),[](const auto& a,const auto& b){ return a.score<b.score; });
    picked=it->extra>0;
    do1::Choice x{};
    x.move=it->action.move; x.value=it->score; x.depth=complete; x.nodes=nodes;
    x.extensions=extensions; x.hits=laws;
    return x;
  }
};

// One pool: the six players over a shared C1w / HV3 build. act[0] counts decisions where a filter or bonus was
// live at the root, act[1] decisions where it changed the root list (filter) or picked a boosted action (bonus).
struct Pool {
  const C1w& a;
  hv3::Hv3 h3;
  Principles hv11,cautious;
  Bonus none,bait,probe;
  Pool(const C1w& c,const Config& cfg) : a(c),h3{c.fp,c.champ} {
    hv11.mask=5; hv11.flag_exception=true;  // = stage pac arm 5 (HV11, archive/lab/hv11/final.json)
    cautious=hv11; cautious.hold_ply=cfg.e4_hold_ply;
    bait.adj_centi=cfg.e5_adj_centi; bait.toward_centi=cfg.e5_toward_centi; bait.radius=cfg.e5_radius;
    probe.probe_centi=cfg.e6_probe_centi; probe.big_min=cfg.e6_big_min_rank;
  }
  do1::Choice principled(const View& v,const Principles& pr,const Move* last,long long act[2]) const {
    Position p;
    a.root(v,p);
    const int s=v.history.view.viewer;
    expect_value(s==v.history.view.turn,"personal decision required");
    PSearch search{{a.fp.policy.cfg,a.options,s,team_of(s),true,&a.term}};
    search.direct=&a.direct; search.pr=&pr; search.last=last;
    const auto x=search.choose(p);
    act[0]+=search.filtered>0; act[1]+=search.filtered>0;
    return x;
  }
  do1::Choice boosted(const View& v,const Bonus& b,long long act[2]) const {
    Position p;
    a.root(v,p);
    const int s=v.history.view.viewer;
    expect_value(s==v.history.view.turn,"personal decision required");
    BSearch search{{a.fp.policy.cfg,a.options,s,team_of(s),true,&a.term}};
    search.direct=&a.direct; search.view=&v; search.bonus=&b;
    const auto x=search.choose(p);
    act[0]+=search.boosted>0; act[1]+=search.picked;
    return x;
  }
  do1::Choice choose(int code,const View& v,const Move* last,long long act[2]) const {
    switch (code) {
      case 1: return principled(v,hv11,last,act);
      case 2: return a.choose(v);
      case 3: return h3.choose(v);
      case 4: return principled(v,cautious,last,act);
      case 5: return boosted(v,bait,act);
      case 6: return boosted(v,probe,act);
    }
    throw std::runtime_error("unknown EXT1a player");
  }
};

// E5 layouts: library rows with both bombs in the second row (slots 5-7; row 0 forbids bombs), drawn per seat by
// the referee from (seed, split, pair); valid_layout checked. Never visible to any other player.
struct Forward {
  const Panel& panel;
  std::vector<int> rows;
  explicit Forward(const Panel& p) : panel(p) {
    for (int i=0;i<int(panel.rows.size());++i) {
      int front=0;
      for (int k=0;k<kPiecesPerSeat;++k)
        if (panel.rows[i][k]==Bomb && Board::get().node(layout_slot_node(0,k)).r<=1) ++front;
      if (front==2) rows.push_back(i);
    }
    expect_value(rows.size()==110,"forward-bomb library rows");
  }
  int apply(const Config& cfg,int split,int index,int seat,int8_t (&ranks)[kPiecesPerSeat]) const {
    Rng rng(mix_seed(uint64_t(cfg.e5_seed)+uint64_t(seat),uint64_t(split)*1000003ull+uint64_t(index)));
    const int id=rows[rng.below(uint32_t(rows.size()))];
    const auto& row=panel.rows[id];
    std::copy(row.begin(),row.end(),ranks);
    expect_value(valid_layout(ranks),"forward layout rejected by the rules core");
    return id;
  }
};

struct YGame { int result=0,units=0,plies=0; long long act[2][2]{}; Side a,b; };

// Candidate on team `swap` (seats with team_of == swap), opponent on the other team.
inline YGame yard_game(const Panel& panel,const Chooser4* ch,const Pool& pool,const Forward& fwd,const Config& cfg,
                       int cand,int opp,int split,int index,int swap) {
  int8_t ranks[kSeats][kPiecesPerSeat];
  std::array<int,4> ids;
  int first=0;
  layout(panel,ch,split,index,ranks,ids,first);
  for (int s=0;s<kSeats;++s) {
    const int code=team_of(s)==swap ? cand : opp;
    if (code==5) fwd.apply(cfg,split,index,s,ranks[s]);
  }
  State st;
  init_state(st,ranks,first,panel.cfg.rules);
  std::vector<View> seats;
  seats.reserve(4);
  for (int v=0;v<kSeats;++v) seats.emplace_back(observe(st,v,mode(true)));
  Move last[kSeats]{};
  bool has_last[kSeats]{};
  YGame g;
  while (st.result==Result::Ongoing) {
    const int v=st.to_move,side=team_of(v)==swap ? 0 : 1,code=side ? opp : cand;
    const Move* lp=has_last[v] ? &last[v] : nullptr;
    const auto m=(side ? g.b : g.a).play([&]{ return pool.choose(code,seats[v],lp,g.act[side]); });
    expect_value(is_legal(st,m),"illegal match move");
    const bool quiet=st.seat_at[m.to]<0;
    const auto e=step(st,m,panel.cfg.rules);
    if (quiet) { last[v]=m; has_last[v]=true; } else has_last[v]=false;
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(st,j,mode(true)),m,e.outcome,pool.a.fp.policy);
  }
  g.result=int(st.result); g.plies=st.ply;
  const bool won=st.result==Result::Team0Wins || st.result==Result::Team1Wins;
  g.units=won ? 2*int((st.result==Result::Team0Wins)==(swap==0)) : 1;
  return g;
}

// Registered blocks (ops/deals.json, EXT1a allocations on split 1). layouts: 0 library, 1 chooser.
struct Block { int cand,opp,start,pairs,layouts; };
inline const Block kBlocks[]={
  {5,2,24000,150,0},{6,2,24150,150,0},{5,2,24300,150,0},  // validity gate (E5, E6, E5 revision) vs HV8
  {1,2,24500,100,0},{1,3,24600,100,0},{1,4,24700,100,0},{1,5,24800,100,0},{1,6,24900,100,0},  // HV11 library
  {1,2,25000,100,1},{1,4,25100,100,1},                                                         // HV11 chooser
};
inline bool registered(int cand,int opp,int split,int start,int pairs,int layouts) {
  if (split!=1) return false;
  if (start>=23900 && start+pairs<=23950 && pairs<=8) return true;  // smoke / timing block
  for (const auto& b:kBlocks)
    if (b.cand==cand && b.opp==opp && b.start==start && b.pairs==pairs && b.layouts==layouts) return true;
  return false;
}

// ---------------------------------------------------------------- isolation (c1w swap_case pattern)
template<class F> inline int ext_swap(const Panel& panel,const C1w& player,int i,F choose) {
  const int viewer=i%4,first=(viewer+1)%4;
  Rng rng(mix_seed(panel.params.at("isolation").integer()+17,i));
  int8_t ranks[kSeats][kPiecesPerSeat];
  for (auto& r:ranks) generate_layout(r,rng);
  State a,b;
  init_state(a,ranks,first,panel.cfg.rules);
  for (int s=0;s<4;++s) {
    const bool change=i%3==0 ? s==(viewer^2) : i%3==1 ? team_of(s)!=team_of(viewer) : s!=viewer;
    if (change) generate_layout(ranks[s],rng);
  }
  init_state(b,ranks,first,panel.cfg.rules);
  const auto vis=mode(true);
  View x(observe(a,viewer,vis)),y(observe(b,viewer,vis));
  const int hits=common_prefix(a,b,x,y,player.fp.policy,viewer,vis,rng,1+4*(i%3)+8*(i%2));
  expect_value(a.to_move==viewer && same_observation(x.history.view,y.history.view) &&
    x.path.events==y.path.events && x.own==y.own,"public prefix mismatch");
  const auto u=choose(x),w=choose(y),z=choose(x);
  expect_value(identical(u,w) && identical(u,z) && is_legal(a,u.move) && is_legal(b,w.move),"EXT1a isolation or repeat");
  return int(hits>0);
}

inline int extiso(const Panel& panel,const C1w& a,const Config& cfg) {
  const Pool pool(a,cfg);
  std::cout<<"{\"stage\":\"extiso\",\"config_fnv\":\""<<cfg.hash<<"\",\"players\":[";
  bool comma=false;
  for (int code:{1,4,5,6}) {
    // 48 truth swaps: identical + repeat; also whether the filter/bonus was live / acted at that root.
    const auto s=parallel<int>(48,[&](int i) {
      long long q[2]{};
      const int hit=ext_swap(panel,a,i,[&](const View& v){ return pool.choose(code,v,nullptr,q); });
      return hit+2*int(q[0]>0)+4*int(q[1]>0);
    });
    int hits=0,live=0,acted=0;
    for (int x:s) { hits+=x&1; live+=(x>>1)&1; acted+=(x>>2)&1; }
    std::cout<<(comma ? "," : "")<<"{\"code\":"<<code<<",\"swaps\":48,\"identical\":48,\"repeat\":48,\"contacts\":"
             <<hits<<",\"live_cases\":"<<live<<",\"acted_cases\":"<<acted<<"}";
    comma=true;
  }
  // Zero-bonus BSearch = C1w on the same prefixes (the bonus hook changes nothing else).
  const Bonus zero;
  const auto same=parallel<int>(48,[&](int i) {
    int ok=0;
    ext_swap(panel,a,i,[&](const View& v) {
      long long q[2]{};
      const auto x=pool.boosted(v,zero,q),y=a.choose(v);
      ok=identical(x,y);
      return x;
    });
    return ok;
  });
  const int ok=std::accumulate(same.begin(),same.end(),0);
  std::cout<<"],\"zero_bonus_identical_to_hv8\":"<<ok<<",\"fallbacks\":"<<fallbacks<<"}"<<std::endl;
  expect_value(ok==48 && !fallbacks,"EXT1a zero-bonus identity");
  return 0;
}

inline int yard(const Panel& panel,const C1w& a,const Config& cfg,const std::string& chosen,int cand,int opp,int split,
                int start,int pairs,const std::string& lay) {
  expect_value(lay=="library" || lay=="chooser","layouts library|chooser");
  const int layouts=lay=="chooser";
  expect_value(cand>=1 && cand<=6 && opp>=1 && opp<=6 && registered(cand,opp,split,start,pairs,layouts),
               "EXT1a registered block");
  const Chooser4 ch(panel,chosen);  // always loaded (pins the chosen list); used only for chooser layouts
  const Pool pool(a,cfg);
  const Forward fwd(panel);
  const auto games=parallel<YGame>(2*pairs,[&](int i) {
    return yard_game(panel,layouts ? &ch : nullptr,pool,fwd,cfg,cand,opp,split,start+i/2,i%2);
  });
  for (int i=0;i<2*pairs;++i) {
    const auto& g=games[i];
    std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<start+i/2<<",\"swap\":"<<i%2
      <<",\"cand\":\"E"<<cand<<"\",\"opp\":\"E"<<opp<<"\",\"layouts\":\""<<lay<<"\",\"config_fnv\":\""<<cfg.hash
      <<"\",\"result\":"<<g.result<<",\"units\":"<<g.units<<",\"plies\":"<<g.plies
      <<",\"act_a\":["<<g.act[0][0]<<','<<g.act[0][1]<<"],\"act_b\":["<<g.act[1][0]<<','<<g.act[1][1]
      <<"],\"a\":"; g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
  }
  std::cout<<std::flush;
  expect_value(!fallbacks,"fallback in yard");
  return 0;
}
// ---------------------------------------------------------------- MX1 league records (split 0, data/derived/fw1/<dir>)
// Per game, seeded by (seed, index): a pairing from four mixes (tests/ext/league.json), each team homogeneous;
//   holder  E4 or E1 vs one of {E1, E2, E4, E5}
//   bait    E5 vs one of {E2, E1, E4}
//   base    E2 or E1 vs E3 or E5
//   current E1 vs one of {E1, E4, E5} (panel generator: every game has the current champion; mix id 4)
//   self    E1 vs E1 with light exploration (first explore_moves own moves, p explore_milli/1000, a move within
//           delta_centi/100 of the best root score of HV11's own filtered shortlist)
// The first-drawn side goes to a random team. Layouts: odd index chooser, even index library deal (split 0);
// E5 seats always use their forward-bomb rows (ids[s] = row). Rec codes: E1 6, E2 0, E3 3, E4 4, E5 5.
struct LeagueCfg {
  int holder_milli=0,bait_milli=0,base_milli=0,current_milli=0,self_milli=0,delta_centi=0,explore_milli=0,explore_moves=0;
  uint64_t hash=0;
  static LeagueCfg load(const std::string& file) {
    const auto text=read_text(file);
    const auto j=parse_json(text);
    LeagueCfg c;
    c.holder_milli=j.at("holder_milli").integer(); c.bait_milli=j.at("bait_milli").integer();
    c.base_milli=j.at("base_milli").integer(); c.self_milli=j.at("self_milli").integer();
    c.current_milli=j.at("current_milli").integer();
    c.delta_centi=j.at("delta_centi").integer(); c.explore_milli=j.at("explore_milli").integer();
    c.explore_moves=j.at("explore_moves").integer();
    expect_value(c.holder_milli+c.bait_milli+c.base_milli+c.current_milli+c.self_milli==1000 && c.current_milli>=0 && c.delta_centi>0 &&
                 c.explore_milli>=0 && c.explore_milli<=1000 && c.explore_moves>=0,"league config range");
    c.hash=fnv1a(text.data(),text.size());
    return c;
  }
};
inline constexpr int kRecCode[7]={-1,6,0,3,4,5,-1};  // E-code -> Rec player code

// PSearch::choose with the final root shortlist kept (exploration only; checked identical to PSearch on each use).
struct XPSearch : PSearch {
  std::vector<std::pair<Move,double>> list;
  do1::Choice choose(const Position& root) {
    first_ply=root.board.ply;
    struct Cand { do1::Action action; double quick,score; size_t path; };
    std::vector<Cand> top;
    std::vector<std::vector<hv::Forecast>> memory;
    final_iteration=opt.depth==2;
    auto all=do1::actions(root,false,cfg);
    std::vector<do1::Action> keep;
    for (const auto& a:all) if (!violates(root,a.move,*pr,last)) keep.push_back(a);
    if (keep.empty()) keep=all;
    filtered=int(all.size()-keep.size());
    for (auto a:keep) {
      const auto score=root_score(root,a,2,memory.emplace_back());
      top.push_back({a,score,score,memory.size()-1});
    }
    expect_value(!top.empty(),"empty known root");
    const int count=std::min(opt.roots,int(top.size()));
    std::stable_sort(top.begin(),top.end(),[](const auto& a,const auto& b){ return a.quick>b.quick; });
    top.resize(count);
    int complete=2;
    limit=true;
    for (int depth=3;depth<=opt.depth;++depth) {
      final_iteration=depth==opt.depth;
      auto update=top;
      try {
        for (auto& c:update) {
          const double score=root_score(root,c.action,depth,memory[c.path]);
          c.score=opt.blend*score+(1.-opt.blend)*c.score;
        }
      } catch (const v5::detail::OutOfNodes&) { break; }
      top.swap(update); complete=depth;
      if (opt.reduce && depth<opt.depth && top.size()>2) {
        std::stable_sort(top.begin(),top.end(),[](const auto& a,const auto& b){ return a.score>b.score; });
        top.resize(std::max(2,(int(top.size())*(100-opt.reduce)+50)/100));
      }
    }
    const auto it=std::max_element(top.begin(),top.end(),[](const auto& a,const auto& b){ return a.score<b.score; });
    for (const auto& c:top) list.push_back({c.action.move,c.score});
    do1::Choice x{};
    x.move=it->action.move; x.value=it->score; x.depth=complete; x.nodes=nodes;
    x.extensions=extensions; x.hits=laws;
    return x;
  }
};

struct LOut { Rec rec; int mix=0,a=0,b=0,team_a=0; int m40=0; };  // m40: bit s = seat s marshal alive at ply 40

inline LOut league_game(const Panel& panel,const Chooser4& ch,const Pool& pool,const Forward& fwd,const Config& cfg,
                        const LeagueCfg& lc,int index,uint64_t seed) {
  LOut o;
  Rec& r=o.rec;
  r.split=0; r.index=index; r.mode=index&1;
  Rng pick(mix_seed(seed,uint64_t(index)));
  const int u=int(pick.below(1000));
  if (u<lc.holder_milli) { o.mix=0; o.a=pick.below(2) ? 4 : 1; const int b[]={1,2,4,5}; o.b=b[pick.below(4)]; }
  else if (u<lc.holder_milli+lc.bait_milli) { o.mix=1; o.a=5; const int b[]={2,1,4}; o.b=b[pick.below(3)]; }
  else if (u<lc.holder_milli+lc.bait_milli+lc.base_milli) { o.mix=2; o.a=pick.below(2) ? 1 : 2; o.b=pick.below(2) ? 5 : 3; }
  else if (u<lc.holder_milli+lc.bait_milli+lc.base_milli+lc.current_milli) { o.mix=4; o.a=1; const int b[]={1,4,5}; o.b=b[pick.below(3)]; }
  else { o.mix=3; o.a=1; o.b=1; }
  o.team_a=int(pick.below(2));
  int code[kSeats];
  for (int s=0;s<kSeats;++s) { code[s]=team_of(s)==o.team_a ? o.a : o.b; r.player[s]=kRecCode[code[s]]; }
  int8_t ranks[kSeats][kPiecesPerSeat];
  int first=0;
  layout(panel,r.mode ? &ch : nullptr,0,index,ranks,r.ids,first);
  for (int s=0;s<kSeats;++s) if (code[s]==5) r.ids[s]=fwd.apply(cfg,0,index,s,ranks[s]);
  Rng explore(mix_seed(seed+1,uint64_t(index)));
  State st;
  init_state(st,ranks,first,panel.cfg.rules);
  std::vector<View> seats;
  seats.reserve(4);
  for (int v=0;v<kSeats;++v) seats.emplace_back(observe(st,v,mode(true)));
  Move last[kSeats]{};
  bool has_last[kSeats]{};
  int own[kSeats]{};
  bool m40=false;
  const auto marshals=[&] {
    int bits=0;
    for (int n=0;n<kNodes;++n) if (st.seat_at[n]>=0 && st.rank_at[n]==Marshal) bits|=1<<st.seat_at[n];
    return bits;
  };
  long long act[2]{};
  while (st.result==Result::Ongoing) {
    if (!m40 && st.ply>=40) { o.m40=marshals(); m40=true; }
    const int v=st.to_move;
    const Move* lp=has_last[v] ? &last[v] : nullptr;
    const bool roll=o.mix==3 && own[v]++<lc.explore_moves && int(explore.below(1000))<lc.explore_milli;
    Move m;
    if (!roll) m=pool.choose(code[v],seats[v],lp,act).move;
    else {
      Position p;
      pool.a.root(seats[v],p);
      XPSearch xs{{{pool.a.fp.policy.cfg,pool.a.options,v,team_of(v),true,&pool.a.term}}};
      xs.direct=&pool.a.direct; xs.pr=&pool.hv11; xs.last=lp;
      auto x=xs.choose(p);
      expect_value(identical(x,pool.choose(1,seats[v],lp,act)),"shortlist copy differs from HV11");
      std::vector<Move> near;
      for (const auto& [mv,sc]:xs.list) if (!(mv==x.move) && sc>=x.value-.01*lc.delta_centi) near.push_back(mv);
      m=x.move;
      if (!near.empty()) { m=near[explore.below(uint32_t(near.size()))]; r.explored.push_back(st.ply); }
    }
    expect_value(is_legal(st,m),"illegal league move");
    r.moves.push_back(m);
    const bool quiet=st.seat_at[m.to]<0;
    const auto e=step(st,m,panel.cfg.rules);
    if (quiet) { last[v]=m; has_last[v]=true; } else has_last[v]=false;
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(st,j,mode(true)),m,e.outcome,pool.a.fp.policy);
  }
  if (!m40) o.m40=marshals();  // games shorter than 40 plies: status at the end
  r.result=int(st.result);
  expect_value(!fallbacks,"fallback in league");
  return o;
}

inline int league(const Panel& panel,const C1w& a,const Config& cfg,const LeagueCfg& lc,const std::string& chosen,
                  int begin,int count,const std::string& dir,uint64_t seed) {
  expect_value(count>0 && ((begin>=40000 && begin+count<=50000) || (begin>=50000 && begin+count<=70000)),
               "unallocated league deals (split 0: MX1 40000-49999, panel 50000-69999)");
  const Chooser4 ch(panel,chosen);
  const Pool pool(a,cfg);
  const Forward fwd(panel);
  std::mutex lock;
  const auto games=parallel<int>(count,[&](int i) {
    const auto o=league_game(panel,ch,pool,fwd,cfg,lc,begin+i,seed);
    o.rec.save(dir);
    const auto& r=o.rec;
    std::lock_guard<std::mutex> g(lock);
    std::cout<<"{\"index\":"<<r.index<<",\"mode\":"<<r.mode<<",\"mix\":"<<o.mix<<",\"a\":\"E"<<o.a<<"\",\"b\":\"E"<<o.b
      <<"\",\"team_a\":"<<o.team_a<<",\"explored\":"<<r.explored.size()<<",\"result\":"<<r.result<<",\"plies\":"
      <<r.moves.size()<<",\"m40\":"<<o.m40<<",\"cfg\":\""<<cfg.hash<<"\",\"league_cfg\":\""<<lc.hash<<"\"}\n"<<std::flush;
    return 1;
  });
  std::cout<<"{\"stage\":\"league\",\"games\":"<<std::accumulate(games.begin(),games.end(),0)<<",\"fallbacks\":"
           <<fallbacks<<"}"<<std::endl;
  return 0;
}
} // namespace b7::ext
