#pragma once
// PA1 principles audit (diagnosis on dev deals; never a champion as is). HV8's search with a root-move filter that
// expresses one basic principle, using only what the player knows: its own piece (certain in its own belief), its
// own belief row of the target, the ply, and its own previous move. A filtered root keeps every legal action when
// all of them violate. Included by tests/fw1/arena.cpp after C1w, Chooser4, layout(), OGame.
namespace b7 {
struct Principles {
  int mask=0;                     // 1 marshal hold, 2 big pieces avoid likely bombs, 4 no mine ramming, 8 no undo
  int hold_ply=60;
  double tau_bomb=.15,tau_mine=.5;
  bool flag_exception=false;     // PAC: never block a likely flag capture (tests/pac/prereg.json)
};

inline int certain_rank(const do1::Row& r) {
  int k=int(std::max_element(r.begin(),r.end())-r.begin());
  return r[k]>.999 ? k : -1;
}

inline bool violates(const Position& p,const Move& m,const Principles& pr,const Move* last) {
  const int mine=p.board.seat_at[m.from],tgt=p.board.seat_at[m.to];
  const int r=certain_rank(p.at(m.from));
  if (tgt>=0 && team_of(tgt)!=team_of(mine)) {
    const auto& t=p.at(m.to);
    const bool hidden=certain_rank(t)<0;
    if ((pr.mask&1) && r==Marshal && hidden && p.board.ply<pr.hold_ply && !(pr.flag_exception && t[Flag]>.2)) return true;
    if ((pr.mask&2) && r>=Division && hidden && t[Bomb]>pr.tau_bomb) return true;
    if ((pr.mask&4) && r!=Engineer && t[Mine]>pr.tau_mine && !(pr.flag_exception && t[Flag]>=.05)) return true;
    return false;
  }
  return (pr.mask&8) && tgt<0 && last && m.from==last->to && m.to==last->from;
}

// c1w::Search::choose with the root action list filtered (no other change).
struct PSearch : c1w::Search {
  const Principles* pr=nullptr;
  const Move* last=nullptr;
  int filtered=0;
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
    do1::Choice x{};
    x.move=it->action.move; x.value=it->score; x.depth=complete; x.nodes=nodes;
    x.extensions=extensions; x.hits=laws;
    return x;
  }
};

struct PGame { int result=0,units=0,plies=0; long long active=0,decisions=0; Side a,b; };
inline PGame principle_game(const Panel& panel,const Chooser4& ch,const C1w& a,const Principles& pr,int split,int index,int swap) {
  int8_t ranks[kSeats][kPiecesPerSeat];
  std::array<int,4> ids;
  int first=0;
  layout(panel,&ch,split,index,ranks,ids,first);
  State s;
  init_state(s,ranks,first,panel.cfg.rules);
  std::vector<View> seats;
  seats.reserve(4);
  for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
  Move last[kSeats]{};
  bool has_last[kSeats]{};
  PGame g;
  while (s.result==Result::Ongoing) {
    const int v=s.to_move;
    Move m;
    if (team_of(v)==swap) {
      m=g.a.play([&] {
        Position p;
        a.root(seats[v],p);
        PSearch search{{a.fp.policy.cfg,a.options,v,team_of(v),true,&a.term}};
        search.direct=&a.direct; search.pr=&pr; search.last=has_last[v] ? &last[v] : nullptr;
        const auto x=search.choose(p);
        g.active+=search.filtered>0; ++g.decisions;
        return x;
      });
    } else m=g.b.play([&]{ return a.choose(seats[v]); });
    expect_value(is_legal(s,m),"illegal match move");
    const bool quiet=s.seat_at[m.to]<0;
    const auto e=step(s,m,panel.cfg.rules);
    if (quiet) { last[v]=m; has_last[v]=true; } else has_last[v]=false;
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
  }
  g.result=int(s.result); g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  return g;
}
} // namespace b7
