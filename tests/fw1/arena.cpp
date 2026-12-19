// Flywheel round 1 (N11): HV8 self-play with a light B10 mixed pool, and aligned feature extraction with
// per-seat columns (tests/fw1/seat.h). Same compile profile as HV8 (tests/c1w/build.py profile, cap 1496).
// Referee side: records (local data/derived only) keep layout ids; stdout carries aggregates only.
// Stages (hv3-model net first, then):
//   parity <chosen> <h7.jsonl>                         C1w-vs-HV5 games vs HV8's own h7 confirmation hashes
//   xcheck                                             shortlist copy picks the same move as C1w (dev decisions)
//   self <chosen> <split> <begin> <count> <dir> <delta_centi> <explore_milli> <explore_moves> <mix_milli> <seed>
//   extract <out.f32> <stride> <dir>:<begin>:<end>...  (dir hv2:<sub> = HV2 v1 records, fw1:<sub> = v2 records)
//   drops <drops.txt>                                  MD1 decisive-drop anatomy on j1 (tests/md1/drops.py list)
//   bombrows <out.f32> <stride> fw1:j1:20000:23664      BD1 bomb-detector rows (tests/bdet)
//   events <out.f64>                                   VAL1' big-piece attacks on hidden pieces in j1 (local rows)
//   cands <out.f64> <stride> <search 0|1>              OC1 root big-piece attack candidates on hidden pieces (j1)
//   league <chosen> <begin> <count> <dir> <seed> [cfg] MX1 league records (tests/ext/pool.h; cfg default tests/ext/league.json)
//   extiso | yard <chosen> <cand> <opp> <split> <start> <pairs> <library|chooser>   EXT1a pool (tests/ext/pool.h)
#include "../b7/fie/arena_checks.h"
#include "../hv2/search.h"
#include "../c1w/search.h"
#include "../c1w/registered.h"
#include "seat.h"
#include "../bdet/detector.h"
#include <cstdlib>
#include <filesystem>
#include <memory>
#include <mutex>
#include <set>

#ifndef B7_SEARCH_CAP
#error "B7_SEARCH_CAP is a compile argument"
#endif

namespace b7 {
// ---------------------------------------------------------------- players (verbatim from tests/c1w/arena.cpp)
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

// Root shortlist of the C1w search: c1w::Search::choose with the final shortlist kept (no other change).
struct XSearch : c1w::Search {
  std::vector<std::pair<Move,double>> list;
  do1::Choice choose(const Position& root) {
    first_ply=root.board.ply;
    struct Cand { do1::Action action; double quick,score; size_t path; };
    std::vector<Cand> top;
    std::vector<std::vector<hv::Forecast>> memory;
    final_iteration=opt.depth==2;
    for (auto a:do1::actions(root,false,cfg)) {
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
    const auto it=std::max_element(top.begin(),top.end(),[](const auto& a,const auto& b){
      return a.score<b.score;
    });
    for (const auto& c:top) list.push_back({c.action.move,c.score});
    do1::Choice x{};
    x.move=it->action.move; x.value=it->score; x.depth=complete; x.nodes=nodes;
    x.extensions=extensions; x.hits=laws;
    return x;
  }
};

struct C1w : WithTerm {
  c1w::Direct direct;
  C1w(const FrozenParts& p,const Belief3& c,const Native& n)
    : WithTerm(p,c,n),direct(reg::kModel,reg::kForm,reg::kA,reg::kB,reg::kKCenti) {
    expect_value(direct.model.fingerprint==reg::kFingerprint,"not the registered C1w model");
  }
  do1::Choice run(const View& v,int cap=0) const {  // = tests/c1w/arena.cpp C1w::run(v,true,false,cap)
    Position p;
    root(v,p);
    int s=v.history.view.viewer;
    expect_value(s==v.history.view.turn,"personal decision required");
    hv::Options opt=options;
    if (cap) opt.cap=cap;
    c1w::Search search{fp.policy.cfg,opt,s,team_of(s),true,&term};
    search.direct=&direct;
    return search.choose(p);
  }
  do1::Choice shortlist(const View& v,int cap,std::vector<std::pair<Move,double>>& out) const {
    Position p;
    root(v,p);
    int s=v.history.view.viewer;
    expect_value(s==v.history.view.turn,"personal decision required");
    hv::Options opt=options;
    if (cap) opt.cap=cap;
    XSearch search{{fp.policy.cfg,opt,s,team_of(s),true,&term}};
    search.direct=&direct;
    const auto x=search.choose(p);
    out=search.list;
    return x;
  }
  do1::Choice choose(const View& v) const { return run(v); }
};

// HV7/HV8 layout chooser draw (verbatim logic of tests/c1w/arena.cpp Chooser4).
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
};

// Seat ranks: library deal (ids -1) or chooser rows by seat (team 0 seats 0,2 <- rows 0,1; team 1 seats 1,3 <- 2,3).
inline void layout(const Panel& panel,const Chooser4* ch,int split,int index,int8_t ranks[kSeats][kPiecesPerSeat],
                   std::array<int,4>& ids,int& first) {
  const auto d=panel.deal(split,index);
  first=d.first;
  ids={-1,-1,-1,-1};
  if (!ch) { for (int s=0;s<kSeats;++s) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]); return; }
  const auto c=ch->pick(split,index);
  for (int s=0;s<kSeats;++s) {
    const int k=team_of(s)==0 ? s/2 : 2+s/2;
    std::copy(panel.rows[c[k]].begin(),panel.rows[c[k]].end(),ranks[s]);
    ids[s]=c[k];
    expect_value(valid_layout(ranks[s]),"chosen layout rejected");
  }
}

// ---------------------------------------------------------------- v2 records (local, data/derived/fw1/<dir>)
// header: 2, dark, split, index, result, mode(0 library, 1 chooser), ids[4], player[4], explored; then explored
// plies (int each), then moves. Player codes: 0 HV8 (EXT1a E2), 1 HV5 (= HV7 player), 2 HV8 at half cap; MX1 league
// (tests/ext/pool.h league): 3 HV3 (E3), 4 E4 cautious marshal-holder, 5 E5 bomb-bait, 6 HV11 (E1). In league records
// ids[s] >= 0 also marks an E5 forward-bomb library row on a library deal (extract rebuilds layouts from ids).
struct Rec {
  int split=0,index=0,result=0,mode=0;
  std::array<int,4> ids{-1,-1,-1,-1},player{};
  std::vector<int> explored;
  std::vector<Move> moves;
  static std::string path(const std::string& dir,int index) {
    return "data/derived/fw1/"+dir+"/g-"+std::to_string(index)+".bin";
  }
  void save(const std::string& dir) const {
    const auto file=path(dir,index);
    std::filesystem::create_directories(std::filesystem::path(file).parent_path());
    expect_value(!std::filesystem::exists(file) && result>0,"completed games only, no overwrite");
    std::ofstream out(file,std::ios::binary);
    const int h[15]={2,1,split,index,result,mode,ids[0],ids[1],ids[2],ids[3],player[0],player[1],player[2],
                     player[3],int(explored.size())};
    out.write(reinterpret_cast<const char*>(h),sizeof(h));
    out.write(reinterpret_cast<const char*>(explored.data()),std::streamsize(explored.size()*sizeof(int)));
    out.write(reinterpret_cast<const char*>(moves.data()),std::streamsize(moves.size()*sizeof(Move)));
    out.close();
    expect_value(bool(out),"record stream");
  }
  static Rec load(const std::string& file) {
    std::ifstream in(file,std::ios::binary);
    int h[15]{};
    in.read(reinterpret_cast<char*>(h),sizeof(h));
    expect_value(bool(in) && h[0]==2 && h[1]==1 && h[4]>0 && h[14]>=0,"v2 record header");
    Rec r;
    r.split=h[2]; r.index=h[3]; r.result=h[4]; r.mode=h[5];
    for (int k=0;k<4;++k) { r.ids[k]=h[6+k]; r.player[k]=h[10+k]; }
    r.explored.resize(h[14]);
    in.read(reinterpret_cast<char*>(r.explored.data()),std::streamsize(r.explored.size()*sizeof(int)));
    for (Move m;in.read(reinterpret_cast<char*>(&m),sizeof(m));) r.moves.push_back(m);
    expect_value(in.eof() && !r.moves.empty(),"v2 record body");
    return r;
  }
};

// ---------------------------------------------------------------- self-play (flywheel data)
struct SelfCfg { int delta_centi,explore_milli,explore_moves,mix_milli; uint64_t seed; };
struct SelfOut { Rec rec; Side side[3]; };

inline SelfOut self_game(const Panel& panel,const Chooser4& ch,const C1w& a,int split,int index,const SelfCfg& c) {
  SelfOut o;
  Rec& r=o.rec;
  r.split=split; r.index=index; r.mode=index&1;
  Rng pool(mix_seed(c.seed,uint64_t(index)));
  if (int(pool.below(1000))<c.mix_milli) {  // one team from the neighbour pool
    const int team=int(pool.below(2)),code=1+int(pool.below(2));
    for (int s=0;s<kSeats;++s) if (team_of(s)==team) r.player[s]=code;
  }
  Rng explore(mix_seed(c.seed+1,uint64_t(index)));
  int8_t ranks[kSeats][kPiecesPerSeat];
  int first=0;
  layout(panel,r.mode ? &ch : nullptr,split,index,ranks,r.ids,first);
  State s;
  init_state(s,ranks,first,panel.cfg.rules);
  std::vector<View> seats;
  seats.reserve(4);
  for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
  int own[kSeats]{};
  while (s.result==Result::Ongoing) {
    const int v=s.to_move,code=r.player[v];
    // Exploration only for C1w-based seats (codes 0, 2), in their first explore_moves own moves.
    const bool roll=code!=1 && own[v]++<c.explore_moves && int(explore.below(1000))<c.explore_milli;
    const int cap=code==2 ? B7_SEARCH_CAP/2 : 0;
    const auto m=o.side[code].play([&] {
      if (code==1) return a.WithTerm::choose(seats[v]);
      if (!roll) return a.run(seats[v],cap);
      std::vector<std::pair<Move,double>> list;
      auto x=a.shortlist(seats[v],cap,list);
      std::vector<Move> near;
      for (const auto& [mv,sc]:list) if (!(mv==x.move) && sc>=x.value-.01*c.delta_centi) near.push_back(mv);
      if (!near.empty()) {
        x.move=near[explore.below(uint32_t(near.size()))];
        r.explored.push_back(s.ply);
      }
      return x;
    });
    expect_value(is_legal(s,m),"illegal self-play move");
    r.moves.push_back(m);
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
  }
  r.result=int(s.result);
  expect_value(!fallbacks,"fallback in self-play");
  return o;
}

inline int self(const Panel& panel,const C1w& a,const Chooser4& ch,int split,int begin,int count,
                const std::string& dir,const SelfCfg& c) {
  expect_value(split==0 && begin>=20000 && begin+count<=30000 && count>0,"unallocated self-play deals");
  expect_value(c.delta_centi>0 && c.explore_milli>=0 && c.explore_milli<=1000 && c.explore_moves>=0 &&
               c.mix_milli>=0 && c.mix_milli<=1000,"self-play configuration");
  std::mutex lock;
  const auto games=parallel<int>(count,[&](int i) {
    const auto o=self_game(panel,ch,a,split,begin+i,c);
    o.rec.save(dir);
    const auto& r=o.rec;
    std::lock_guard<std::mutex> g(lock);
    std::cout<<std::setprecision(10)<<"{\"index\":"<<r.index<<",\"mode\":"<<r.mode<<",\"players\":["<<r.player[0]
      <<','<<r.player[1]<<','<<r.player[2]<<','<<r.player[3]<<"],\"explored\":"<<r.explored.size()
      <<",\"result\":"<<r.result<<",\"plies\":"<<r.moves.size()<<",\"sides\":[";
    for (int k=0;k<3;++k) { std::cout<<(k ? "," : ""); o.side[k].emit(); }
    std::cout<<"]}\n"<<std::flush;
    return 1;
  });
  std::cout<<"{\"stage\":\"self\",\"games\":"<<std::accumulate(games.begin(),games.end(),0)<<",\"fallbacks\":"
           <<fallbacks<<"}"<<std::endl;
  return 0;
}

// ---------------------------------------------------------------- parity with HV8's frozen confirmation games
// build/c1w/runs/h7.jsonl = HV8 (C1w) vs HV5 on chooser layouts, split 2 from 9500; compare moves_fnv per game.
inline int parity(const Panel& panel,const C1w& a,const Chooser4& ch,const std::string& h7) {
  std::ifstream in(h7);
  std::vector<std::pair<int,std::string>> want;  // (2*(pair-9500)+swap, moves_fnv)
  for (std::string line;std::getline(in,line) && want.size()<8;) {
    const auto field=[&](const std::string& k) {
      const auto p=line.find("\""+k+"\":");
      expect_value(p!=std::string::npos,"h7 field");
      auto q=p+k.size()+3;
      if (line[q]=='"') ++q;
      return line.substr(q,line.find_first_of(",\"}",q)-q);
    };
    want.push_back({2*(std::stoi(field("pair"))-9500)+std::stoi(field("swap")),field("moves_fnv")});
  }
  expect_value(want.size()==8,"h7 rows");
  const WithTerm& five=a;
  const auto got=parallel<uint64_t>(8,[&](int i) {
    const int id=want[i].first,index=9500+id/2,swap=id%2;
    int8_t ranks[kSeats][kPiecesPerSeat];
    std::array<int,4> ids;
    int first=0;
    layout(panel,&ch,2,index,ranks,ids,first);
    State s;
    init_state(s,ranks,first,panel.cfg.rules);
    std::vector<View> seats;
    seats.reserve(4);
    for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
    uint64_t h=0xCBF29CE484222325ull;
    while (s.result==Result::Ongoing) {
      const int v=s.to_move;
      const auto m=team_of(v)==swap ? a.choose(seats[v]).move : five.choose(seats[v]).move;
      h=fnv1a(&m,sizeof(m),h);
      const auto e=step(s,m,panel.cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
    }
    return h;
  });
  int same=0;
  for (int i=0;i<8;++i) same+=std::to_string(got[i])==want[i].second;
  std::cout<<"{\"stage\":\"parity\",\"games\":8,\"identical\":"<<same<<"}"<<std::endl;
  expect_value(same==8,"HV8 parity");
  return 0;
}

// Shortlist copy = C1w choice on 300 decisions (h5 records split 1 2400-2499 as in tests/c1w parity; 3 per game,
// the third at half cap).
inline int xcheck(const Panel& panel,const C1w& a) {
  const auto rows=parallel<int>(100,[&](int i) {
    Replay g(panel,a.fp.policy,2400+i);
    int ok=0;
    for (int k=1;k<=3;++k) {
      const auto& v=g.seek(k*int(g.tape.moves.size())/4);
      const int cap=k==3 ? B7_SEARCH_CAP/2 : 0;
      std::vector<std::pair<Move,double>> list;
      const auto x=a.run(v,cap),y=a.shortlist(v,cap,list);
      bool in=false;
      for (const auto& [m,sc]:list) in|=m==y.move && sc==y.value;
      ok+=identical(x,y) && in && list.size()>=1;
    }
    return ok;
  });
  const int ok=std::accumulate(rows.begin(),rows.end(),0);
  std::cout<<"{\"stage\":\"xcheck\",\"decisions\":300,\"identical\":"<<ok<<"}"<<std::endl;
  expect_value(ok==300,"shortlist copy differs");
  return 0;
}

// ---------------------------------------------------------------- extraction (as tests/c1/extract_fd.cpp + seats)
// Row = 47 features, then plies-to-own-flag-loss, result (+1/0/-1 for the row's team), index, ply, viewer, team,
// source (0 HV2 v1 record, 1 fw1 library, 2 fw1 chooser, 3 MX1 league library, 4 MX1 league chooser), mix (0 pure,
// 1 row team neighbour, 2 opponent neighbour; MX1 league rows: 100 + 10 x row team's player code + opponent's code).
constexpr int kExtra=8;
constexpr int kRow=fw1::kAll+kExtra;

struct Game { int split,index,result,source,mix_team=-1; std::array<int,2> code{-1,-1}; std::array<int,4> ids{-1,-1,-1,-1};
              std::vector<Move> moves; };

inline Game read_game(const std::string& kind,const std::string& file) {
  Game g{};
  if (kind=="hv2") {
    const auto r=hv2::Record::load(file);
    expect_value(r.dark==1,"four-dark record");
    g.split=r.split; g.index=r.index; g.result=r.result; g.source=0; g.moves=r.moves;
    return g;
  }
  const auto r=Rec::load(file);
  g.split=r.split; g.index=r.index; g.result=r.result; g.source=1+r.mode; g.ids=r.ids; g.moves=r.moves;
  if (kind=="mx1") {  // league: both seats of a team play the same code
    expect_value(r.player[0]==r.player[2] && r.player[1]==r.player[3],"league team codes");
    g.source=3+r.mode; g.code={r.player[0],r.player[1]};
    return g;
  }
  for (int s=0;s<kSeats;++s) if (r.player[s]) g.mix_team=team_of(s);
  return g;
}

inline std::vector<float> extract(const Panel& panel,const C1w& a,const Game& r,int stride) {
  std::vector<float> rows;
  int8_t ranks[kSeats][kPiecesPerSeat];
  int first=0;
  const auto d=panel.deal(r.split,r.index);
  first=d.first;
  for (int s=0;s<kSeats;++s) {
    if (r.ids[s]<0) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
    else std::copy(panel.rows[r.ids[s]].begin(),panel.rows[r.ids[s]].end(),ranks[s]);
  }
  const auto& cfg=panel.cfg;
  std::vector<std::array<int,2>> next(r.moves.size()+1,{1<<20,1<<20});
  {
    State s;
    init_state(s,ranks,first,cfg.rules);
    std::vector<int> loss[2];
    for (size_t t=0;t<r.moves.size();++t) {
      expect_value(s.result==Result::Ongoing && is_legal(s,r.moves[t]),"record replay");
      const auto e=step(s,r.moves[t],cfg.rules);
      for (int j=0;j<kSeats;++j) if (e.exit_reason[j]==ExitReason::FlagRemoved) loss[team_of(j)].push_back(int(t));
    }
    expect_value(int(s.result)==r.result,"record result");
    for (int side=0;side<2;++side) {
      size_t k=0;
      for (size_t t=0;t<next.size();++t) {
        while (k<loss[side].size() && loss[side][k]<int(t)) ++k;
        if (k<loss[side].size()) next[t][side]=loss[side][k];
      }
    }
  }
  fallbacks=0;
  try {
    State s;
    init_state(s,ranks,first,cfg.rules);
    std::vector<View> seats;
    seats.reserve(kSeats);
    for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)));
    const int win=r.result==int(Result::Team0Wins) ? 0 : r.result==int(Result::Team1Wins) ? 1 : -1;
    for (size_t t=0;t<r.moves.size();++t) {
      if (int(t)%stride==0) {
        const int v=s.to_move;
        expect_value(seats[v].history.view.viewer==v && seats[v].history.view.turn==v,"decision view");
        Position root;
        a.root(seats[v],root);
        const double own=do1::evaluate(root,team_of(v),cfg,false);
        for (int team:{team_of(v),team_of(v)^1}) {
          const double hand=team==team_of(v) ? own : -own;
          const auto f=fw1::features(root,team,v,hand,cfg.value.values);
          rows.insert(rows.end(),f.begin(),f.end());
          const float extra[kExtra]={float(std::min(next[t][team]-int(t),1<<20)),
            float(win<0 ? 0 : win==team ? 1 : -1),float(r.index),float(t),float(v),float(team),float(r.source),
            float(r.code[0]>=0 ? 100+10*r.code[team]+r.code[team^1] : r.mix_team<0 ? 0 : r.mix_team==team ? 1 : 2)};
          rows.insert(rows.end(),extra,extra+kExtra);
        }
      }
      const auto m=r.moves[t];
      const auto e=step(s,m,cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
    }
  } catch (const std::exception&) {
    rows.clear();  // whole game dropped (e.g. a constrain fallback); counted, never partially kept
  }
  fallbacks=0;
  return rows;
}

inline int extract_all(const Panel& panel,const C1w& a,const std::string& out,int stride,
                       const std::vector<std::string>& specs) {
  std::vector<std::pair<std::string,std::string>> files;
  for (const auto& spec:specs) {
    const auto p1=spec.find(':'),p2=spec.find(':',p1+1),p3=spec.find(':',p2+1);
    expect_value(p1!=std::string::npos && p2!=std::string::npos && p3!=std::string::npos,"kind:dir:begin:end");
    const auto kind=spec.substr(0,p1),dir=spec.substr(p1+1,p2-p1-1);
    const int b=std::stoi(spec.substr(p2+1,p3-p2-1)),e=std::stoi(spec.substr(p3+1));
    expect_value(kind=="hv2" || kind=="fw1" || kind=="mx1","record kind");
    for (int i=b;i<e;++i) {
      const auto f=kind=="hv2" ? hv2::Record::path(dir,1,i) : Rec::path(dir,i);
      if (std::filesystem::exists(f)) files.push_back({kind,f});
    }
  }
  const auto rows=parallel<std::vector<float>>(int(files.size()),[&](int i) {
    return extract(panel,a,read_game(files[i].first,files[i].second),stride);
  });
  std::ofstream o(out,std::ios::binary);
  long long n=0;
  int dropped=0;
  for (const auto& r:rows) {
    dropped+=r.empty();
    o.write(reinterpret_cast<const char*>(r.data()),std::streamsize(r.size()*sizeof(float)));
    n+=static_cast<long long>(r.size()/kRow);
  }
  o.close();
  expect_value(bool(o),"rows stream");
  std::cout<<"{\"stage\":\"extract\",\"games\":"<<files.size()<<",\"dropped\":"<<dropped<<",\"rows\":"<<n
           <<",\"cols\":"<<kRow<<"}"<<std::endl;
  return 0;
}


// ---------------------------------------------------------------- BQ1 belief quality (referee-side measurement only)
// For each decision (every `stride` plies) of a finished j1 record, the viewer's root belief is built in four layers
// exactly as HV8 builds it: L0 public prior (do2::predict), L1 HV1 hand inference (fp.root), L2 HV3 (champ.apply),
// L3 B7 net (= Candidate::root, what HV8 plays with). Every piece the viewer cannot see (enemies rel 1/3, partner
// rel 2) is scored against the referee's true rank. The player never receives the truth; only aggregates leave.
constexpr int kLayers=4,kPhases=4,kRel=2,kBins=10,kTaus=6;
constexpr double kTau[kTaus]={.5,.6,.7,.8,.9,1.};
struct BQ {
  double n[kLayers][kRel][kPhases]{},ll[kLayers][kRel][kPhases]{},pt[kLayers][kRel][kPhases]{},top[kLayers][kRel][kPhases]{};
  double rn[kLayers][RankCount]{},rll[kLayers][RankCount]{},rtop[kLayers][RankCount]{};
  double cal_n[kBins]{},cal_p[kBins]{},cal_hit[kBins]{};   // L3, every (enemy piece, rank) pair
  double flag_n[kLayers][kPhases]{},flag_p[kLayers][kPhases]{},flag_top[kLayers][kPhases]{};
  double src_n[2][kLayers]{},src_ll[2][kLayers]{};                 // enemy pieces by layout source (library, chooser)
  double tau_n[kPhases]{},tau_ll[kTaus][kPhases]{};                 // L3 enemy pieces, per-piece tempered p^(1/tau)
  long long decisions=0;
  void add(const BQ& o) {
    auto sum=[](auto& a,const auto& b,size_t k){ double* x=reinterpret_cast<double*>(&a); const double* y=reinterpret_cast<const double*>(&b); for (size_t i=0;i<k;++i) x[i]+=y[i]; };
    sum(n,o.n,sizeof(n)/8); sum(ll,o.ll,sizeof(ll)/8); sum(pt,o.pt,sizeof(pt)/8); sum(top,o.top,sizeof(top)/8);
    sum(rn,o.rn,sizeof(rn)/8); sum(rll,o.rll,sizeof(rll)/8); sum(rtop,o.rtop,sizeof(rtop)/8);
    sum(cal_n,o.cal_n,kBins); sum(cal_p,o.cal_p,kBins); sum(cal_hit,o.cal_hit,kBins);
    sum(flag_n,o.flag_n,sizeof(flag_n)/8); sum(flag_p,o.flag_p,sizeof(flag_p)/8); sum(flag_top,o.flag_top,sizeof(flag_top)/8);
    sum(src_n,o.src_n,sizeof(src_n)/8); sum(src_ll,o.src_ll,sizeof(src_ll)/8); sum(tau_n,o.tau_n,kPhases); sum(tau_ll,o.tau_ll,sizeof(tau_ll)/8);
    decisions+=o.decisions;
  }
};
inline int phase_of(int ply) { return ply<40 ? 0 : ply<100 ? 1 : ply<180 ? 2 : 3; }

inline BQ belief_game(const Panel& panel,const C1w& a,const Game& r,int stride) {
  BQ q;
  int8_t ranks[kSeats][kPiecesPerSeat];
  const auto d=panel.deal(r.split,r.index);
  for (int s=0;s<kSeats;++s) {
    if (r.ids[s]<0) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
    else std::copy(panel.rows[r.ids[s]].begin(),panel.rows[r.ids[s]].end(),ranks[s]);
  }
  const auto& cfg=panel.cfg;
  State s;
  init_state(s,ranks,d.first,cfg.rules);
  std::vector<View> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)));
  fallbacks=0;
  try {
    for (size_t t=0;t<r.moves.size();++t) {
      if (int(t)%stride==0) {
        const int v=s.to_move;
        const auto& view=seats[v];
        const auto& h=view.history;
        Position L[kLayers];
        L[0]=do2::predict(h,a.fp.prior);
        L[1]=a.fp.root(h,view.trace);
        a.root(view,L[3]);
        { Position tmp; joint_root(a.fp,a.champ,view,tmp); L[2]=tmp; }
        const int ph=phase_of(int(t));
        for (int n=0;n<kNodes;++n) {
          const int owner=h.view.seat_at(n);
          if (owner<0 || owner==v || h.view.rank_at(n)!=Unknown) continue;
          const int rel=owner==(v^2) ? 1 : 0, truth=s.rank_at[n];
          for (int l=0;l<kLayers;++l) {
            const auto& row=L[l].at(n);
            const double pt=std::max(double(row[truth]),1e-9);
            const int best=int(std::max_element(row.begin(),row.end())-row.begin());
            q.n[l][rel][ph]+=1; q.ll[l][rel][ph]-=std::log(pt); q.pt[l][rel][ph]+=pt; q.top[l][rel][ph]+=best==truth;
            if (!rel) { q.rn[l][truth]+=1; q.rll[l][truth]-=std::log(pt); q.rtop[l][truth]+=best==truth;
                        q.src_n[r.source==2][l]+=1; q.src_ll[r.source==2][l]-=std::log(pt); }
          }
          if (!rel) {
            const auto& row=L[3].at(n);
            q.tau_n[ph]+=1;
            for (int k=0;k<kTaus;++k) {
              double z=0;
              for (int j=0;j<RankCount;++j) if (row[j]>0) z+=std::pow(double(row[j]),1./kTau[k]);
              q.tau_ll[k][ph]-=std::log(std::max(std::pow(double(row[truth]),1./kTau[k])/z,1e-9));
            }
            for (int k=0;k<RankCount;++k) {
              const int b=std::min(kBins-1,int(row[k]*kBins));
              q.cal_n[b]+=1; q.cal_p[b]+=row[k]; q.cal_hit[b]+=k==truth;
            }
          }
        }
        for (int e:{(v+1)%kSeats,(v+3)%kSeats}) {   // enemy flags still hidden
          if (s.out[e] || s.flag_revealed[e]) continue;
          int hq[2]; double m[kLayers][2]{};
          bool hidden=true;
          for (int j=0;j<2;++j) { hq[j]=bd1::hq(e,j); hidden&=h.view.seat_at(hq[j])==e && h.view.rank_at(hq[j])==Unknown; }
          if (!hidden) continue;
          const int truth=s.rank_at[hq[0]]==Flag ? 0 : 1;
          for (int l=0;l<kLayers;++l) {
            for (int j=0;j<2;++j) m[l][j]=L[l].at(hq[j])[Flag];
            const double z=m[l][0]+m[l][1];
            const double pc=z>0 ? m[l][truth]/z : .5;
            q.flag_n[l][ph]+=1; q.flag_p[l][ph]+=pc; q.flag_top[l][ph]+=m[l][truth]>m[l][1-truth];
          }
        }
        ++q.decisions;
      }
      const auto m=r.moves[t];
      const auto e=step(s,m,cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
    }
  } catch (const std::exception&) { q=BQ{}; }
  fallbacks=0;
  return q;
}

inline int belief_audit(const Panel& panel,const C1w& a,int stride,const std::string& spec) {
  const auto p1=spec.find(':'),p2=spec.find(':',p1+1),p3=spec.find(':',p2+1);
  expect_value(spec.substr(0,p1)=="fw1","fw1 records");
  const auto dir=spec.substr(p1+1,p2-p1-1);
  const int b=std::stoi(spec.substr(p2+1,p3-p2-1)),e=std::stoi(spec.substr(p3+1));
  std::vector<std::string> files;
  for (int i=b;i<e;++i) if (std::filesystem::exists(Rec::path(dir,i))) files.push_back(Rec::path(dir,i));
  const auto parts=parallel<BQ>(int(files.size()),[&](int i){ return belief_game(panel,a,read_game("fw1",files[i]),stride); });
  BQ t;
  int dropped=0;
  for (const auto& x:parts) { t.add(x); dropped+=x.decisions==0; }
  const char* lay[kLayers]={"prior","hv1","hv3","b7"};
  std::cout<<std::setprecision(6)<<"{\"stage\":\"belief\",\"games\":"<<files.size()<<",\"dropped\":"<<dropped
    <<",\"decisions\":"<<t.decisions<<",\"stride\":"<<stride<<",\"phases\":\"<40,40-99,100-179,180+\",\"layers\":{";
  for (int l=0;l<kLayers;++l) {
    std::cout<<(l ? "," : "")<<"\""<<lay[l]<<"\":{";
    for (int rel=0;rel<kRel;++rel) {
      std::cout<<(rel ? "," : "")<<"\""<<(rel ? "partner" : "enemy")<<"\":[";
      for (int ph=0;ph<kPhases;++ph) {
        const double c=std::max(1.,t.n[l][rel][ph]);
        std::cout<<(ph ? "," : "")<<"["<<t.n[l][rel][ph]<<','<<t.ll[l][rel][ph]/c<<','<<t.pt[l][rel][ph]/c<<','<<t.top[l][rel][ph]/c<<"]";
      }
      std::cout<<"]";
    }
    std::cout<<",\"enemy_by_rank\":[";
    for (int k=0;k<RankCount;++k) { const double c=std::max(1.,t.rn[l][k]); std::cout<<(k ? "," : "")<<"["<<t.rn[l][k]<<','<<t.rll[l][k]/c<<','<<t.rtop[l][k]/c<<"]"; }
    std::cout<<"],\"flag_hq\":[";
    for (int ph=0;ph<kPhases;++ph) { const double c=std::max(1.,t.flag_n[l][ph]); std::cout<<(ph ? "," : "")<<"["<<t.flag_n[l][ph]<<','<<t.flag_p[l][ph]/c<<','<<t.flag_top[l][ph]/c<<"]"; }
    std::cout<<"]}";
  }
  std::cout<<"},\"enemy_ll_by_source\":{";
  for (int src=0;src<2;++src) {
    std::cout<<(src ? "," : "")<<"\""<<(src ? "chooser" : "library")<<"\":["<<t.src_n[src][0];
    for (int l=0;l<kLayers;++l) std::cout<<','<<t.src_ll[src][l]/std::max(1.,t.src_n[src][l]);
    std::cout<<"]";
  }
  std::cout<<"},\"b7_tempered_ll_by_phase\":{";
  for (int k=0;k<kTaus;++k) {
    std::cout<<(k ? "," : "")<<"\""<<kTau[k]<<"\":[";
    for (int ph=0;ph<kPhases;++ph) std::cout<<(ph ? "," : "")<<t.tau_ll[k][ph]/std::max(1.,t.tau_n[ph]);
    std::cout<<"]";
  }
  std::cout<<"},\"b7_calibration_enemy\":[";
  for (int k=0;k<kBins;++k) { const double c=std::max(1.,t.cal_n[k]); std::cout<<(k ? "," : "")<<"["<<t.cal_n[k]<<','<<t.cal_p[k]/c<<','<<t.cal_hit[k]/c<<"]"; }
  std::cout<<"],\"cells\":\"[count, mean log loss (nat), mean p(true), top-1 rate]; by_rank [count, log loss, top-1]; flag_hq [count, p(true HQ), top-1]; calibration [count, mean p, hit rate]\"}"<<std::endl;
  return 0;
}


// ---------------------------------------------------------------- FH1 flag-location oracle (diagnosis only)
// HV8 whose root belief is told, by the referee, which HQ holds each live enemy's flag (private rows only; public
// rows unchanged; constrain() propagates). Everything else is HV8's own belief and search. Never a player: the
// truth enters only through this diagnosis arm, to measure what flag knowledge is worth (BACKLOG FH1).
inline thread_local long long fh_stats[6]{};  // decisions, enemies live+hidden, hq not own piece, hq visible, constrain fail, injected
inline do1::Choice flag_oracle_choose(const C1w& a,const View& v,const State& truth,int& injected) {
  ++fh_stats[0];
  Position p;
  a.root(v,p);
  const int s=v.history.view.viewer;
  for (int e:{(s+1)%kSeats,(s+3)%kSeats}) {
    if (truth.out[e] || truth.flag_revealed[e]) continue;
    ++fh_stats[1];
    const auto saved=p.p;
    bool changed=false;
    for (int j=0;j<2;++j) {
      const int n=bd1::hq(e,j);
      if (p.board.seat_at[n]!=e) { ++fh_stats[2]; continue; }
      if (v.history.view.rank_at(n)!=Unknown) { ++fh_stats[3]; continue; }
      auto& row=p.p[p.board.id_at[n]];
      if (truth.rank_at[n]==Flag) row=do1::certain(Flag);
      else { row[Flag]=0; double z=0; for (double x:row) z+=x; if (z<=0) continue; for (double& x:row) x/=z; }
      p.refresh(n); changed=true;
    }
    if (!changed) continue;
    try { p.constrain(e,false); ++injected; ++fh_stats[5]; }
    catch (const std::exception&) { ++fh_stats[4]; p.p=saved; for (int n=0;n<kNodes;++n) if (p.board.seat_at[n]==e) p.refresh(n); }
  }
  expect_value(s==v.history.view.turn,"personal decision required");
  c1w::Search search{a.fp.policy.cfg,a.options,s,team_of(s),true,&a.term};
  search.direct=&a.direct;
  return search.choose(p);
}

struct OGame { int result=0,units=0,plies=0; long long injected=0; Side a,b; };

// ---------------------------------------------------------------- BO1 bomb-identity oracle (diagnosis only)
// HV8 whose root belief is told, by the referee, which hidden enemy pieces are bombs (private rows only; every
// hidden enemy piece becomes certainly-bomb or certainly-not-bomb; constrain() propagates). Never a player.
// arm: 0 full (BO1); 1 only before ply 40; 2 only enemy pieces within 2 moves of own marshal/corps/division;
// 3 half-way: every hidden enemy piece p(bomb) -> (p + truth)/2, other ranks rescaled (BO2).
inline thread_local int g_oracle_cap=0;  // N70: node cap override for the oracle arm (0 = HV8 cap)
inline do1::Choice bomb_oracle_choose(const C1w& a,const View& v,const State& truth,int& injected,int arm=0) {
  Position p;
  a.root(v,p);
  const int s=v.history.view.viewer;
  const auto& dist=v5::detail::move_dist();
  std::vector<int> tops;
  for (int n=0;n<kNodes;++n)
    if (truth.seat_at[n]==s && (truth.rank_at[n]==Marshal || truth.rank_at[n]==Corps || truth.rank_at[n]==Division))
      tops.push_back(n);  // own pieces: the viewer knows its own ranks
  const bool active=(arm!=1 || v.history.view.ply<40) && arm!=-2;
  for (int e:{(s+1)%kSeats,(s+3)%kSeats}) {
    if (truth.out[e] || !active) continue;
    const auto saved=p.p;
    bool changed=false;
    for (int n=0;n<kNodes;++n) {
      if (p.board.seat_at[n]!=e || v.history.view.rank_at(n)!=Unknown) continue;
      if (arm==2) {
        bool near=false;
        for (int t:tops) near|=dist.piece[n][t]<=2;
        if (!near) continue;
      }
      auto& row=p.p[p.board.id_at[n]];
      if (arm==3) {
        const double target=truth.rank_at[n]==Bomb ? 1. : 0.;
        const double pb=.5*(row[Bomb]+target), rest=1.-row[Bomb];
        for (int k=0;k<RankCount;++k) if (k!=Bomb) row[k]=rest>0 ? row[k]*(1.-pb)/rest : 0.;
        row[Bomb]=pb;
        if (rest<=0 && pb<1) { row=saved[p.board.id_at[n]]; continue; }
      } else if (truth.rank_at[n]==Bomb) row=do1::certain(Bomb);
      else {
        row[Bomb]=0;
        double z=0;
        for (double x:row) z+=x;
        if (z<=0) continue;
        for (double& x:row) x/=z;
      }
      p.refresh(n); changed=true;
    }
    if (!changed) continue;
    try { p.constrain(e,false); ++injected; }
    catch (const std::exception&) { p.p=saved; for (int n=0;n<kNodes;++n) if (p.board.seat_at[n]==e) p.refresh(n); }
  }
  expect_value(s==v.history.view.turn,"personal decision required");
  hv::Options capped=a.options;
  if (g_oracle_cap) capped.cap=g_oracle_cap;
  c1w::Search search{a.fp.policy.cfg,capped,s,team_of(s),true,&a.term};
  search.direct=&a.direct;
  return search.choose(p);
}

inline OGame oracle_game(const Panel& panel,const Chooser4& ch,const C1w& a,int split,int index,int swap,int bomb=-1) {
  int8_t ranks[kSeats][kPiecesPerSeat];
  std::array<int,4> ids;
  int first=0;
  layout(panel,&ch,split,index,ranks,ids,first);
  State s;
  init_state(s,ranks,first,panel.cfg.rules);
  std::vector<View> seats;
  seats.reserve(4);
  for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
  OGame g;
  while (s.result==Result::Ongoing) {
    const int v=s.to_move;
    int inj=0;
    const auto m=team_of(v)==swap ? g.a.play([&]{return bomb!=-1 ? bomb_oracle_choose(a,seats[v],s,inj,bomb) : flag_oracle_choose(a,seats[v],s,inj);})
                                  : g.b.play([&]{return a.choose(seats[v]);});
    g.injected+=inj;
    expect_value(is_legal(s,m),"illegal match move");
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
  }
  g.result=int(s.result); g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  return g;
}


// ---------------------------------------------------------------- K1 leaf weight recheck (diagnosis on dev deals)
// HV8 with the same c1w-s1 model and form, only k changed (registered k_centi 1040 = 0.5 x lambda_cal 20.80).
inline OGame k_game(const Panel& panel,const Chooser4& ch,const C1w& a,const c1w::Direct& dk,int split,int index,int swap) {
  int8_t ranks[kSeats][kPiecesPerSeat];
  std::array<int,4> ids;
  int first=0;
  layout(panel,&ch,split,index,ranks,ids,first);
  State s;
  init_state(s,ranks,first,panel.cfg.rules);
  std::vector<View> seats;
  seats.reserve(4);
  for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
  OGame g;
  const auto mine=[&](const View& v) {
    Position p;
    a.root(v,p);
    const int sv=v.history.view.viewer;
    c1w::Search search{a.fp.policy.cfg,a.options,sv,team_of(sv),true,&a.term};
    search.direct=&dk;
    return search.choose(p);
  };
  while (s.result==Result::Ongoing) {
    const int v=s.to_move;
    const auto m=team_of(v)==swap ? g.a.play([&]{return mine(seats[v]);}) : g.b.play([&]{return a.choose(seats[v]);});
    expect_value(is_legal(s,m),"illegal match move");
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
  }
  g.result=int(s.result); g.plies=s.ply;
  const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
  g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
  return g;
}

// ---------------------------------------------------------------- MD1 anatomy of decisive drops (referee side)
// drops.txt lines "index loser_team drop_ply plies control_start" (tests/md1/drops.py, LR1's largest loser drop).
// Each decisive j1 game is replayed; in the drop window [drop-8, drop+4] and in a non-overlapping control window of
// the same length, every collision is scored with the attacker's own HV8 root belief (C1w::root, built on its turn)
// against the referee's ranks. The loser team's largest material loss in the window is classified:
//   0 a belief miss    own attack lost material, p(true defender rank) <= .2 or E[defender value] < .6 x true value
//   1 b expected       own attack lost material, p(true) >= .5 or outcome = the belief's most likely outcome
//   2 e mid            own attack lost material, neither of the above
//   3 c attacked       a winner-team attack took the loser's piece
//   4 d flag/elim      the step removed a loser seat (flag taken or exhaustion)
//   5 d none           the loser lost no material in the window
// Class 0-3 also kept "excluding eliminations" (largest collision-piece loss). The loser's belief about a winner
// attacker comes from the defending seat's root at its own last decision (the attacker cannot move in between).
// Aggregates only leave the process: no layouts, ids or per-piece answers.
constexpr int kMdCls=6,kMdKinds=2;
struct MD {
  double cls[kMdKinds][kPhases][kMdCls]{},cls_x[kMdKinds][kPhases][kMdCls]{};
  double lost[kMdKinds][kMdCls][RankCount]{},lost_x[kMdKinds][kMdCls][RankCount]{};
  double a_n[kMdKinds]{},a_pt[kMdKinds]{},a_pmax[kMdKinds]{},a_ev[kMdKinds]{},a_low[kMdKinds]{},a_under[kMdKinds]{};
  double c_n[kMdKinds]{},c_seen[kMdKinds]{},c_pt[kMdKinds]{},c_low[kMdKinds]{},c_public[kMdKinds]{};
  double c_out[kMdKinds][4]{},c_att[kMdKinds][RankCount]{},c_wpt[kMdKinds]{},c_wlow[kMdKinds]{};  // (c) outcome, winner attacker rank, winner p(true)
  // per collision [kind][mover loser?][mover lost material?]: n, sum p(true), n p<=.2, sum (V-E), n modal match
  double col[kMdKinds][2][2][5]{};
  double loss[kMdKinds][kPhases][2]{},windows[kMdKinds][kPhases]{};   // gross window loss [loser, winner]
  long long games=0,dropped=0,no_control=0,root_fail=0;
  void add(const MD& o) {
    auto sum=[](auto& a,const auto& b){ double* x=reinterpret_cast<double*>(&a); const double* y=reinterpret_cast<const double*>(&b); for (size_t i=0;i<sizeof(a)/8;++i) x[i]+=y[i]; };
    sum(cls,o.cls); sum(cls_x,o.cls_x); sum(lost,o.lost); sum(lost_x,o.lost_x); sum(a_n,o.a_n); sum(a_pt,o.a_pt);
    sum(a_pmax,o.a_pmax); sum(a_ev,o.a_ev); sum(a_low,o.a_low); sum(a_under,o.a_under); sum(c_n,o.c_n); sum(c_seen,o.c_seen);
    sum(c_pt,o.c_pt); sum(c_low,o.c_low); sum(c_public,o.c_public); sum(c_out,o.c_out); sum(c_att,o.c_att); sum(c_wpt,o.c_wpt); sum(c_wlow,o.c_wlow); sum(col,o.col); sum(loss,o.loss); sum(windows,o.windows);
    games+=o.games; dropped+=o.dropped; no_control+=o.no_control; root_fail+=o.root_fail;
  }
};
struct MdLine { int index,loser,drop,plies,control; };
struct MdEvent {
  bool collision=false,loser_attacks=false,elim=false;
  int att=-1,def=-1,lost_rank=-1; Outcome out=Outcome::Move;
  double loss=0,piece_loss=0,winner_loss=0,pt=-1,pmax=0,ev=0,vtrue=0; bool modal=false;
  double dpt=-1; bool dseen=false,dpublic=false;   // defending loser seat's belief about a winner attacker
};

template<class V> double team_material(const State& s,int team,const V& values) {
  double m=0;
  for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0 && team_of(s.seat_at[n])==team) m+=values[s.rank_at[n]];
  return m;
}

inline int md_class(const MdEvent& e,bool with_elim) {
  if ((with_elim ? e.loss : e.piece_loss)<=0) return 5;
  if (with_elim && e.elim) return 4;
  if (!e.collision) return 4;
  if (!e.loser_attacks) return 3;
  if (e.pt>=0 && (e.pt<=.2 || (e.vtrue>0 && e.ev<.6*e.vtrue))) return 0;
  if (e.pt>=.5 || e.modal) return 1;
  return 2;
}

inline void md_window(MD& q,int kind,int ph,const std::vector<MdEvent>& ev) {
  q.windows[kind][ph]+=1;
  for (int pass=0;pass<2;++pass) {
    const MdEvent* best=nullptr;
    for (const auto& e:ev) {
      const double l=pass==0 ? e.loss : e.piece_loss;
      if (l>0 && (!best || l>(pass==0 ? best->loss : best->piece_loss))) best=&e;
    }
    const int c=best ? md_class(*best,pass==0) : 5;
    (pass==0 ? q.cls : q.cls_x)[kind][ph][c]+=1;
    if (!best || c>3) continue;
    (pass==0 ? q.lost : q.lost_x)[kind][c][best->lost_rank]+=1;
    if (pass) continue;
    if (c==0) {
      q.a_n[kind]+=1; q.a_pt[kind]+=best->pt; q.a_pmax[kind]+=best->pmax; q.a_ev[kind]+=best->vtrue-best->ev;
      q.a_low[kind]+=best->pt<=.2; q.a_under[kind]+=best->vtrue>0 && best->ev<.6*best->vtrue;
    }
    if (c==3) {
      q.c_n[kind]+=1; q.c_out[kind][int(best->out)]+=1; q.c_att[kind][best->att]+=1;
      if (best->pt>=0) { q.c_wpt[kind]+=best->pt; q.c_wlow[kind]+=best->pt<=.2; }
      if (best->dseen) { q.c_seen[kind]+=1; q.c_pt[kind]+=best->dpt; q.c_low[kind]+=best->dpt<=.2; q.c_public[kind]+=best->dpublic; }
    }
  }
  for (const auto& e:ev) {
    q.loss[kind][ph][0]+=e.loss; q.loss[kind][ph][1]+=e.winner_loss;
    if (!e.collision || e.pt<0) continue;
    auto& c=q.col[kind][e.loser_attacks][e.loser_attacks ? e.piece_loss>0 : e.winner_loss>0];
    c[0]+=1; c[1]+=e.pt; c[2]+=e.pt<=.2; c[3]+=e.vtrue-e.ev; c[4]+=e.modal;
  }
}

inline MD drop_game(const Panel& panel,const C1w& a,const MdLine& L) {
  MD q;
  const auto r=read_game("fw1",Rec::path("j1",L.index));
  expect_value(r.index==L.index && int(r.moves.size())==L.plies,"drop line vs record");
  expect_value(r.result==int(L.loser==0 ? Result::Team1Wins : Result::Team0Wins),"drop loser vs record result");
  int8_t ranks[kSeats][kPiecesPerSeat];
  const auto d=panel.deal(r.split,r.index);
  for (int s=0;s<kSeats;++s) {
    if (r.ids[s]<0) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
    else std::copy(panel.rows[r.ids[s]].begin(),panel.rows[r.ids[s]].end(),ranks[s]);
  }
  const auto& cfg=panel.cfg;
  const auto& values=cfg.value.values;
  const int lo[kMdKinds]={std::max(0,L.drop-8),L.control},hi[kMdKinds]={std::min(L.plies-1,L.drop+4),L.control+12};
  int end=hi[0];
  if (L.control>=0) end=std::max(end,hi[1]);
  auto inside=[&](int t,int k,int pad){ return (k==0 || L.control>=0) && t>=lo[k]-pad && t<=hi[k]; };
  State s;
  init_state(s,ranks,d.first,cfg.rules);
  std::vector<View> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)));
  std::vector<MdEvent> ev[kMdKinds];
  std::unique_ptr<Position> last[kSeats];
  int last_ply[kSeats]={-99,-99,-99,-99};
  fallbacks=0;
  try {
    for (int t=0;t<=end;++t) {
      const int v=s.to_move;
      const Move m=r.moves[t];
      const bool in0=inside(t,0,0),in1=inside(t,1,0);
      const bool collide=s.seat_at[m.to]>=0;
      std::unique_ptr<Position> root;
      if ((in0 || in1) && collide) {
        root=std::make_unique<Position>();
        a.root(seats[v],*root);
      } else if (team_of(v)==L.loser && (inside(t,0,4) || inside(t,1,4))) {
        root=std::make_unique<Position>();
        a.root(seats[v],*root);
      }
      MdEvent e;
      if (collide) {
        e.collision=true; e.loser_attacks=team_of(v)==L.loser;
        e.att=s.rank_at[m.from]; e.def=s.rank_at[m.to];
        const int dseat=s.seat_at[m.to];
        if (root) {
          const auto& row=root->at(m.to);
          e.pt=row[e.def]; e.pmax=*std::max_element(row.begin(),row.end()); e.vtrue=values[e.def];
          double po[4]{};
          for (int k=0;k<RankCount;++k) { e.ev+=row[k]*values[k]; if (row[k]>0) po[int(resolve(e.att,k,cfg.rules))]+=row[k]; }
          const auto actual=resolve(e.att,e.def,cfg.rules);
          e.modal=int(std::max_element(po,po+4)-po)==int(actual);
        }
        if (!e.loser_attacks && last[dseat] && t-last_ply[dseat]<=4) {
          const auto& row=last[dseat]->at(m.from);
          e.dseen=true; e.dpt=row[e.att]; e.dpublic=seats[dseat].history.view.rank_at(m.from)!=Unknown;
        }
      }
      if (root && team_of(v)==L.loser) { last[v]=std::move(root); last_ply[v]=t; }
      const double before[2]={team_material(s,0,values),team_material(s,1,values)};
      const auto info=step(s,m,cfg.rules);
      const double after[2]={team_material(s,0,values),team_material(s,1,values)};
      e.out=info.outcome;
      e.loss=before[L.loser]-after[L.loser]; e.winner_loss=before[L.loser^1]-after[L.loser^1];
      for (int j=0;j<kSeats;++j) if ((info.eliminated_mask>>j)&1 && team_of(j)==L.loser) e.elim=true;
      if (collide) {
        const bool att_dies=e.out==Outcome::DefenderWins || e.out==Outcome::BothRemoved;
        const bool def_dies=e.out==Outcome::AttackerWins || e.out==Outcome::BothRemoved;
        if (e.loser_attacks && att_dies) { e.piece_loss=values[e.att]; e.lost_rank=e.att; }
        if (!e.loser_attacks && def_dies) { e.piece_loss=values[e.def]; e.lost_rank=e.def; }
        if (e.piece_loss<=0 && e.lost_rank<0) e.lost_rank=e.loser_attacks ? e.att : e.def;
      }
      if (in0) ev[0].push_back(e);
      if (in1) ev[1].push_back(e);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,info.outcome,a.fp.policy);
    }
    md_window(q,0,phase_of(L.drop),ev[0]);
    if (L.control>=0) md_window(q,1,phase_of(L.control+8),ev[1]); else ++q.no_control;
    q.games=1;
  } catch (const std::exception&) { q=MD{}; q.dropped=1; }
  fallbacks=0;
  return q;
}

inline int drops_audit(const Panel& panel,const C1w& a,const std::string& file) {
  std::ifstream in(file);
  std::vector<MdLine> lines;
  for (MdLine x;in>>x.index>>x.loser>>x.drop>>x.plies>>x.control;) {
    expect_value(x.index>=20000 && x.index<23664 && (x.loser==0 || x.loser==1) && x.drop>=0 && x.drop<x.plies &&
                 x.control<x.plies-12,"drop line");
    lines.push_back(x);
  }
  expect_value(in.eof() && lines.size()==3070,"drops file (3070 decisive LR1 games)");
  const auto parts=parallel<MD>(int(lines.size()),[&](int i){ return drop_game(panel,a,lines[i]); });
  MD t;
  for (const auto& x:parts) t.add(x);
  auto arr=[](const double* p,int n){ std::cout<<"["; for (int i=0;i<n;++i) std::cout<<(i ? "," : "")<<p[i]; std::cout<<"]"; };
  std::cout<<std::setprecision(6)<<"{\"stage\":\"drops\",\"games\":"<<t.games<<",\"dropped\":"<<t.dropped
    <<",\"no_control\":"<<t.no_control<<",\"classes\":\"a,b,e,c,d_flag_elim,d_none\",\"phases\":\"<40,40-99,100-179,180+\"";
  const char* kn[kMdKinds]={"drop","control"};
  for (int k=0;k<kMdKinds;++k) {
    std::cout<<",\""<<kn[k]<<"\":{\"windows\":"; arr(t.windows[k],kPhases);
    std::cout<<",\"cls\":["; for (int p=0;p<kPhases;++p) { std::cout<<(p ? "," : ""); arr(t.cls[k][p],kMdCls); }
    std::cout<<"],\"cls_x\":["; for (int p=0;p<kPhases;++p) { std::cout<<(p ? "," : ""); arr(t.cls_x[k][p],kMdCls); }
    std::cout<<"],\"lost\":["; for (int c=0;c<kMdCls;++c) { std::cout<<(c ? "," : ""); arr(t.lost[k][c],RankCount); }
    std::cout<<"],\"lost_x\":["; for (int c=0;c<kMdCls;++c) { std::cout<<(c ? "," : ""); arr(t.lost_x[k][c],RankCount); }
    std::cout<<"],\"a\":[" <<t.a_n[k]<<','<<t.a_pt[k]<<','<<t.a_pmax[k]<<','<<t.a_ev[k]<<','<<t.a_low[k]<<','<<t.a_under[k]
      <<"],\"c\":["<<t.c_n[k]<<','<<t.c_seen[k]<<','<<t.c_pt[k]<<','<<t.c_low[k]<<','<<t.c_public[k]<<"],\"c_out\":"; arr(t.c_out[k],4); std::cout<<",\"c_att\":"; arr(t.c_att[k],RankCount);
    std::cout<<",\"c_w\":["<<t.c_wpt[k]<<','<<t.c_wlow[k]<<"],\"loss\":[";
    for (int p=0;p<kPhases;++p) { std::cout<<(p ? "," : ""); arr(t.loss[k][p],2); }
    std::cout<<"],\"col\":[";
    for (int m=0;m<2;++m) for (int l=0;l<2;++l) { std::cout<<(m||l ? "," : ""); arr(t.col[k][m][l],5); }
    std::cout<<"]}";
  }
  std::cout<<",\"cells\":\"a=[n,sum p(true),sum p(max),sum (V-E),n p<=.2,n E<.6V]; c=[n,n belief seen,sum p(true attacker),n p<=.2,n public]; "
    "loss per phase [loser,winner] gross sums; col [(winner moves,no loss),(winner moves,winner lost),(loser moves,no loss),"
    "(loser moves,loser lost)] each [n,sum p(true),n p<=.2,sum (V-E),n modal outcome]\"}"<<std::endl;
  return 0;
}

// ---------------------------------------------------------------- VAL1' big-piece attacks on hidden pieces
// Every j1 collision whose attacker is a marshal, corps or division and whose defender is unknown to the attacker's
// seat. Referee side (truth for measurement only): ranks, outcome, final result. Attacker side: its own HV8 root
// belief (C1w::root on its turn) about the defender, hand (do1::evaluate), leaf (hand + C1w term) and the expected
// non-marshal material difference. Rows go to a local file (build/, never published); stdout carries counts only.
// Row (doubles): game, ply, seat, team, player code, explored, att, def, outcome, result(+1/0/-1 attacker team),
// own-team marshals, enemy marshals, hand, leaf, non-marshal diff, own seat marshal alive, own flag revealed,
// plies, p[12].
constexpr int kEvRow=18+RankCount;
struct EvOut { std::vector<double> rows,expl; long long collisions=0,big=0,big_hidden=0,dropped=0,marshal_deaths=0,
                                                 marshal_deaths_40=0; };

inline EvOut event_game(const Panel& panel,const C1w& a,int index) {
  EvOut o;
  const auto rec=Rec::load(Rec::path("j1",index));
  const auto r=read_game("fw1",Rec::path("j1",index));
  const std::set<int> explored(rec.explored.begin(),rec.explored.end());
  int8_t ranks[kSeats][kPiecesPerSeat];
  const auto d=panel.deal(r.split,r.index);
  for (int s=0;s<kSeats;++s) {
    if (r.ids[s]<0) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
    else std::copy(panel.rows[r.ids[s]].begin(),panel.rows[r.ids[s]].end(),ranks[s]);
  }
  const auto& cfg=panel.cfg;
  const auto& values=cfg.value.values;
  const int win=r.result==int(Result::Team0Wins) ? 0 : r.result==int(Result::Team1Wins) ? 1 : -1;
  fallbacks=0;
  try {
    State s;
    init_state(s,ranks,d.first,cfg.rules);
    std::vector<View> seats;
    seats.reserve(kSeats);
    for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)));
    for (size_t t=0;t<r.moves.size();++t) {
      const int v=s.to_move,team=team_of(v);
      const Move m=r.moves[t];
      expect_value(s.result==Result::Ongoing && is_legal(s,m),"record replay");
      const bool collide=s.seat_at[m.to]>=0;
      const int att=s.rank_at[m.from];
      o.collisions+=collide;
      const bool big=collide && (att==Marshal || att==Corps || att==Division);
      o.big+=big;
      if (explored.count(int(t))) {  // (b) explored ply: game, ply, team, code, collision, attacker rank, defender hidden
        const double x[7]={double(r.index),double(t),double(team),double(rec.player[v]),double(collide),double(att),
          double(collide && seats[v].history.view.rank_at(m.to)==Unknown)};
        o.expl.insert(o.expl.end(),x,x+7);
      }
      if (big && seats[v].history.view.rank_at(m.to)==Unknown) {
        ++o.big_hidden;
        Position root;
        a.root(seats[v],root);
        const double hand=do1::evaluate(root,team,cfg,false);
        const double leaf=hand+a.direct.term(root,team,v,hand,values);
        double nonm=0;
        int mar[2]{},own_seat_marshal=0;
        for (int n=0;n<kNodes;++n) {
          const int seat=s.seat_at[n];
          if (seat<0) continue;
          if (s.rank_at[n]==Marshal) { ++mar[team_of(seat)]; own_seat_marshal+=seat==v; }
          const auto& p=root.at(n);
          double e=0;
          for (int k=0;k<RankCount;++k) if (k!=Marshal) e+=p[k]*values[k];
          nonm+=(team_of(seat)==team ? 1. : -1.)*e;
        }
        const auto& p=root.at(m.to);
        const double row[18]={double(r.index),double(t),double(v),double(team),double(rec.player[v]),
          double(explored.count(int(t))),double(att),double(s.rank_at[m.to]),double(int(resolve(att,s.rank_at[m.to],cfg.rules))),
          double(win<0 ? 0 : win==team ? 1 : -1),double(mar[team]),double(mar[team^1]),hand,leaf,nonm,
          double(own_seat_marshal),double(s.flag_revealed[v]),double(r.moves.size())};
        o.rows.insert(o.rows.end(),row,row+18);
        for (int k=0;k<RankCount;++k) o.rows.push_back(p[k]);
      }
      int before=0,after=0;
      for (int n=0;n<kNodes;++n) before+=s.seat_at[n]>=0 && s.rank_at[n]==Marshal;
      const auto info=step(s,m,cfg.rules);
      for (int n=0;n<kNodes;++n) after+=s.seat_at[n]>=0 && s.rank_at[n]==Marshal;
      o.marshal_deaths+=before-after;
      if (t<40) o.marshal_deaths_40+=before-after;
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,info.outcome,a.fp.policy);
    }
    expect_value(int(s.result)==r.result,"record result");
  } catch (const std::exception&) { o=EvOut{}; o.dropped=1; }
  fallbacks=0;
  return o;
}

inline int events_audit(const Panel& panel,const C1w& a,const std::string& out) {
  constexpr int kBegin=20000,kEnd=23664;
  const auto parts=parallel<EvOut>(kEnd-kBegin,[&](int i){ return event_game(panel,a,kBegin+i); });
  std::ofstream o(out,std::ios::binary),ox(out+".explored",std::ios::binary);
  EvOut t;
  long long rows=0,expl=0;
  for (const auto& x:parts) {
    o.write(reinterpret_cast<const char*>(x.rows.data()),std::streamsize(x.rows.size()*sizeof(double)));
    ox.write(reinterpret_cast<const char*>(x.expl.data()),std::streamsize(x.expl.size()*sizeof(double)));
    expl+=static_cast<long long>(x.expl.size()/7);
    rows+=static_cast<long long>(x.rows.size()/kEvRow);
    t.collisions+=x.collisions; t.big+=x.big; t.big_hidden+=x.big_hidden; t.dropped+=x.dropped;
    t.marshal_deaths+=x.marshal_deaths; t.marshal_deaths_40+=x.marshal_deaths_40;
  }
  o.close(); ox.close();
  expect_value(bool(o) && bool(ox),"events stream");
  const auto& c=panel.cfg;
  std::cout<<std::setprecision(8)<<"{\"stage\":\"events\",\"games\":"<<kEnd-kBegin<<",\"dropped\":"<<t.dropped
    <<",\"rows\":"<<rows<<",\"explored_plies\":"<<expl<<",\"cols\":"<<kEvRow<<",\"collisions\":"<<t.collisions<<",\"big\":"<<t.big
    <<",\"big_hidden\":"<<t.big_hidden<<",\"marshal_deaths\":"<<t.marshal_deaths<<",\"marshal_deaths_lt40\":"
    <<t.marshal_deaths_40<<",\"values\":[";
  for (int k=0;k<RankCount;++k) std::cout<<(k ? "," : "")<<c.value.values[k];
  std::cout<<"],\"exposure\":"<<c.exposure<<",\"threat\":"<<c.value.threat<<"}"<<std::endl;
  return 0;
}

// ---------------------------------------------------------------- OC1 root attack candidates (chosen and not)
// Replays j1 games with (index/2)%stride==0 (both layout modes of a pair). At every decision whose mover has a legal
// marshal/corps/division move onto an enemy piece unknown to its seat, one row per such candidate move. Attacker side:
// its HV8 root belief row of the target; for C1w seats (codes 0, 2, not explored plies) the C1w root shortlist with
// scores (the same search as self-play, cap halved for code 2). Referee side (labels only): defender rank, outcome,
// final result. Rows go to a local file (build/); stdout carries counts only.
// Row (doubles): game, ply, seat, team, code, explored, chosen, att, def, outcome, result, own-team marshals,
// enemy marshals, candidates at this decision, searched, in shortlist, score, best score of shortlist moves that are
// not candidates, played move score, search pick == played, played move is a candidate, p[12].
constexpr int kCdRow=21+RankCount;
struct CdOut { std::vector<double> rows; long long decisions=0,cand=0,searched=0,pick_same=0,dropped=0; };

inline CdOut cand_game(const Panel& panel,const C1w& a,int index,bool search) {
  CdOut o;
  const auto rec=Rec::load(Rec::path("j1",index));
  const auto r=read_game("fw1",Rec::path("j1",index));
  const std::set<int> explored(rec.explored.begin(),rec.explored.end());
  int8_t ranks[kSeats][kPiecesPerSeat];
  const auto d=panel.deal(r.split,r.index);
  for (int s=0;s<kSeats;++s) {
    if (r.ids[s]<0) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
    else std::copy(panel.rows[r.ids[s]].begin(),panel.rows[r.ids[s]].end(),ranks[s]);
  }
  const auto& cfg=panel.cfg;
  const int win=r.result==int(Result::Team0Wins) ? 0 : r.result==int(Result::Team1Wins) ? 1 : -1;
  fallbacks=0;
  try {
    State s;
    init_state(s,ranks,d.first,cfg.rules);
    std::vector<View> seats;
    seats.reserve(kSeats);
    for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)));
    std::vector<Move> legal,cands;
    for (size_t t=0;t<r.moves.size();++t) {
      const int v=s.to_move,team=team_of(v),code=rec.player[v];
      const Move m=r.moves[t];
      expect_value(s.result==Result::Ongoing && is_legal(s,m),"record replay");
      ++o.decisions;
      legal.clear(); cands.clear();
      legal_moves(s,legal);
      for (const auto& x:legal) {
        const int att=s.rank_at[x.from];
        if (s.seat_at[x.to]>=0 && (att==Marshal || att==Corps || att==Division) &&
            seats[v].history.view.rank_at(x.to)==Unknown) cands.push_back(x);
      }
      if (!cands.empty()) {
        Position root;
        a.root(seats[v],root);
        const bool expl=explored.count(int(t))>0;
        const bool srch=search && code!=1 && !expl;
        std::vector<std::pair<Move,double>> list;
        double alt=-1e300,played=std::numeric_limits<double>::quiet_NaN(),same=-1;
        if (srch) {
          const auto x=a.shortlist(seats[v],code==2 ? B7_SEARCH_CAP/2 : 0,list);
          same=x.move==m;
          ++o.searched; o.pick_same+=x.move==m;
          for (const auto& [mv,sc]:list) {
            if (mv==m) played=sc;
            if (std::find(cands.begin(),cands.end(),mv)==cands.end()) alt=std::max(alt,sc);
          }
        }
        const bool played_cand=std::find(cands.begin(),cands.end(),m)!=cands.end();
        int mar[2]{};
        for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0 && s.rank_at[n]==Marshal) ++mar[team_of(s.seat_at[n])];
        for (const auto& x:cands) {
          ++o.cand;
          double in=srch ? 0 : -1,sc=std::numeric_limits<double>::quiet_NaN();
          for (const auto& [mv,scv]:list) if (mv==x) { in=1; sc=scv; }
          const int att=s.rank_at[x.from],def=s.rank_at[x.to];
          const double row[21]={double(r.index),double(t),double(v),double(team),double(code),double(expl),
            double(x==m),double(att),double(def),double(int(resolve(att,def,cfg.rules))),
            double(win<0 ? 0 : win==team ? 1 : -1),double(mar[team]),double(mar[team^1]),double(cands.size()),
            double(srch),in,sc,srch ? alt : std::numeric_limits<double>::quiet_NaN(),played,same,double(played_cand)};
          o.rows.insert(o.rows.end(),row,row+21);
          const auto& p=root.at(x.to);
          for (int k=0;k<RankCount;++k) o.rows.push_back(p[k]);
        }
      }
      const auto info=step(s,m,cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,info.outcome,a.fp.policy);
    }
    expect_value(int(s.result)==r.result,"record result");
  } catch (const std::exception&) { o=CdOut{}; o.dropped=1; }
  fallbacks=0;
  return o;
}

inline int cands_audit(const Panel& panel,const C1w& a,const std::string& out,int stride,int search) {
  constexpr int kBegin=20000,kEnd=23664;
  expect_value(stride>=1 && (search==0 || search==1),"cands arguments");
  std::vector<int> games;
  for (int i=kBegin;i<kEnd;++i) if ((i/2)%stride==0) games.push_back(i);
  const auto parts=parallel<CdOut>(int(games.size()),[&](int i){ return cand_game(panel,a,games[i],search==1); });
  std::ofstream o(out,std::ios::binary);
  CdOut t;
  long long rows=0;
  for (const auto& x:parts) {
    o.write(reinterpret_cast<const char*>(x.rows.data()),std::streamsize(x.rows.size()*sizeof(double)));
    rows+=static_cast<long long>(x.rows.size()/kCdRow);
    t.decisions+=x.decisions; t.cand+=x.cand; t.searched+=x.searched; t.pick_same+=x.pick_same; t.dropped+=x.dropped;
  }
  o.close();
  expect_value(bool(o),"cands stream");
  std::cout<<"{\"stage\":\"cands\",\"games\":"<<games.size()<<",\"stride\":"<<stride<<",\"search\":"<<search
    <<",\"dropped\":"<<t.dropped<<",\"rows\":"<<rows<<",\"cols\":"<<kCdRow<<",\"decisions\":"<<t.decisions
    <<",\"searched\":"<<t.searched<<",\"pick_same\":"<<t.pick_same<<"}"<<std::endl;
  return 0;
}

} // namespace b7
#include "principles.h"
#include "../ext/pool.h"
#include "../p0b/serve.h"
namespace b7 {
// ---------------------------------------------------------------- BD1 bomb detector rows (offline dataset)
// One float32 row per hidden enemy piece of the viewer at every `stride`-th decision of a finished j1 record.
// Features: tests/bdet/features.h (viewer's Observation, its HV8 belief layers, a public move/outcome tracker).
// The referee's truth enters only the label column. Rows stay local (data/derived); stdout carries counts only.
//   0-58 features, 59 label is_bomb, 60 game index, 61 source (1 library, 2 chooser), 62 phase, 63 viewer seat
constexpr int kBdRow=64;
static_assert(bdet::kFeat==59);
inline std::vector<float> bomb_rows_game(const Panel& panel,const C1w& a,const Game& r,int stride) {
  std::vector<float> rows;
  int8_t ranks[kSeats][kPiecesPerSeat];
  const auto d=panel.deal(r.split,r.index);
  for (int s=0;s<kSeats;++s) {
    if (r.ids[s]<0) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
    else std::copy(panel.rows[r.ids[s]].begin(),panel.rows[r.ids[s]].end(),ranks[s]);
  }
  const auto& cfg=panel.cfg;
  State s;
  init_state(s,ranks,d.first,cfg.rules);
  std::vector<View> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)));
  bdet::Tracker tr(seats[0].history.view);
  fallbacks=0;
  try {
    for (size_t t=0;t<r.moves.size();++t) {
      if (int(t)%stride==0) {
        const int v=s.to_move;
        const auto& view=seats[v];
        const auto& o=view.history.view;
        expect_value(o.viewer==v && o.turn==v && o.ply==int(t),"decision view");
        Position L3,L2,L0;
        L0=do2::predict(view.history,a.fp.prior);
        a.root(view,L3);
        joint_root(a.fp,a.champ,view,L2);
        const float meta[kBdRow-bdet::kFeat-1]={float(r.index),float(r.source),float(phase_of(int(t))),float(v)};
        for (int n=0;n<kNodes;++n) {
          const int owner=o.seat_at(n);
          if (owner<0 || team_of(owner)==team_of(v) || o.rank_at(n)!=Unknown) continue;
          expect_value(tr.origin[n]>=0,"tracker");
          float f[kBdRow];
          bdet::features(o,tr,L3,L2,L0,n,int(t),f);
          f[bdet::kFeat]=float(s.rank_at[n]==Bomb);   // referee label
          std::copy(meta,meta+kBdRow-bdet::kFeat-1,f+bdet::kFeat+1);
          rows.insert(rows.end(),f,f+kBdRow);
        }
      }
      const auto m=r.moves[t];
      const Observation before=seats[0].history.view;
      const auto e=step(s,m,cfg.rules);
      tr.advance(before,m,e.outcome,int(t));
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
    }
  } catch (const std::exception&) { rows.clear(); }
  fallbacks=0;
  return rows;
}

inline int bomb_rows(const Panel& panel,const C1w& a,const std::string& out,int stride,const std::string& spec) {
  const auto p1=spec.find(':'),p2=spec.find(':',p1+1),p3=spec.find(':',p2+1);
  expect_value(spec.substr(0,p1)=="fw1" && stride>=1,"fw1 records");
  const auto dir=spec.substr(p1+1,p2-p1-1);
  const int b=std::stoi(spec.substr(p2+1,p3-p2-1)),e=std::stoi(spec.substr(p3+1));
  std::vector<std::string> files;
  for (int i=b;i<e;++i) if (std::filesystem::exists(Rec::path(dir,i))) files.push_back(Rec::path(dir,i));
  const auto parts=parallel<std::vector<float>>(int(files.size()),[&](int i){
    return bomb_rows_game(panel,a,read_game("fw1",files[i]),stride);
  });
  std::ofstream o(out,std::ios::binary);
  long long n=0,bombs=0;
  int dropped=0;
  for (const auto& x:parts) {
    dropped+=x.empty();
    o.write(reinterpret_cast<const char*>(x.data()),std::streamsize(x.size()*sizeof(float)));
    for (size_t k=0;k<x.size();k+=kBdRow) { ++n; bombs+=x[k+59]>.5f; }
  }
  o.close();
  expect_value(bool(o),"rows stream");
  std::cout<<"{\"stage\":\"bombrows\",\"games\":"<<files.size()<<",\"dropped\":"<<dropped<<",\"rows\":"<<n
           <<",\"bombs\":"<<bombs<<",\"cols\":"<<kBdRow<<",\"stride\":"<<stride<<"}"<<std::endl;
  return 0;
}

// BD1 deployment check (no games): on sampled decisions of finished records, inject the detector into the viewer's
// root (tests/bdet/detector.h) and score the root before and after against the referee's ranks (aggregates only).
// Cells [src library/chooser][subset all, ply<40 & near top]: n, bomb LL before, after, 12-rank LL before, after.
struct BI { double c[2][2][5]{}; bdet::InjectStats st; long long decisions=0; };
inline BI inject_game(const Panel& panel,const C1w& a,const bdet::Detector& det,const Game& r,int stride) {
  BI q;
  int8_t ranks[kSeats][kPiecesPerSeat];
  const auto d=panel.deal(r.split,r.index);
  for (int s=0;s<kSeats;++s) {
    if (r.ids[s]<0) std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
    else std::copy(panel.rows[r.ids[s]].begin(),panel.rows[r.ids[s]].end(),ranks[s]);
  }
  const auto& cfg=panel.cfg;
  State s;
  init_state(s,ranks,d.first,cfg.rules);
  std::vector<View> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(true)));
  bdet::Tracker tr(seats[0].history.view);
  const auto& dist=v5::detail::move_dist().piece;
  fallbacks=0;
  try {
    for (size_t t=0;t<r.moves.size();++t) {
      if (int(t)%stride==0) {
        const int v=s.to_move;
        const auto& view=seats[v];
        const auto& o=view.history.view;
        Position L3,L2,L0;
        L0=do2::predict(view.history,a.fp.prior);
        a.root(view,L3);
        joint_root(a.fp,a.champ,view,L2);
        Position P=L3;
        bdet::inject(det,o,tr,P,L2,L0,int(t),q.st);
        ++q.decisions;
        for (int n=0;n<kNodes;++n) {
          const int owner=o.seat_at(n);
          if (owner<0 || team_of(owner)==team_of(v) || o.rank_at(n)!=Unknown) continue;
          bool near=false;
          for (int x=0;x<kNodes;++x) {
            const int k=o.seat_at(x)==v ? o.rank_at(x) : -1;
            near|=(k==Marshal || k==Corps || k==Division) && dist[n][x]<=2;
          }
          const int truth=s.rank_at[n],y=truth==Bomb;
          auto bl=[&](double pb){ pb=std::clamp(pb,1e-6,1.-1e-6); return -std::log(y ? pb : 1.-pb); };
          auto rl=[&](const Position& X){ return -std::log(std::max(double(X.at(n)[truth]),1e-9)); };
          for (int sub=0;sub<2;++sub) {
            if (sub==1 && !(t<40 && near)) continue;
            auto& c=q.c[r.source==2][sub];
            c[0]+=1; c[1]+=bl(L3.at(n)[Bomb]); c[2]+=bl(P.at(n)[Bomb]); c[3]+=rl(L3); c[4]+=rl(P);
          }
        }
      }
      const auto m=r.moves[t];
      const Observation before=seats[0].history.view;
      const auto e=step(s,m,cfg.rules);
      tr.advance(before,m,e.outcome,int(t));
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
    }
  } catch (const std::exception&) { q=BI{}; }
  fallbacks=0;
  return q;
}

inline int bomb_inject(const Panel& panel,const C1w& a,const std::string& model,int stride,const std::string& spec) {
  const bdet::Detector det(model);
  const auto p1=spec.find(':'),p2=spec.find(':',p1+1),p3=spec.find(':',p2+1);
  expect_value(spec.substr(0,p1)=="fw1" && stride>=1,"fw1 records");
  const auto dir=spec.substr(p1+1,p2-p1-1);
  const int b=std::stoi(spec.substr(p2+1,p3-p2-1)),e=std::stoi(spec.substr(p3+1));
  std::vector<std::string> files;
  for (int i=b;i<e;++i) if (std::filesystem::exists(Rec::path(dir,i))) files.push_back(Rec::path(dir,i));
  const auto parts=parallel<BI>(int(files.size()),[&](int i){ return inject_game(panel,a,det,read_game("fw1",files[i]),stride); });
  BI t;
  int dropped=0;
  for (const auto& x:parts) {
    dropped+=x.decisions==0; t.decisions+=x.decisions;
    for (int i=0;i<2;++i) for (int j=0;j<2;++j) for (int k=0;k<5;++k) t.c[i][j][k]+=x.c[i][j][k];
    t.st.pieces+=x.st.pieces; t.st.skipped+=x.st.skipped; t.st.seats+=x.st.seats;
    t.st.constrain_fail+=x.st.constrain_fail; t.st.shift+=x.st.shift;
  }
  std::cout<<std::setprecision(6)<<"{\"stage\":\"bombinject\",\"games\":"<<files.size()<<",\"dropped\":"<<dropped
    <<",\"decisions\":"<<t.decisions<<",\"pieces\":"<<t.st.pieces<<",\"skipped\":"<<t.st.skipped<<",\"seat_constrains\":"
    <<t.st.seats<<",\"constrain_fail\":"<<t.st.constrain_fail<<",\"mean_abs_shift\":"<<t.st.shift/std::max(1LL,t.st.pieces);
  const char* src[2]={"library","chooser"};
  const char* sub[2]={"all","ply<40&near"};
  for (int i=0;i<2;++i) for (int j=0;j<2;++j) {
    const auto& c=t.c[i][j];
    const double n=std::max(1.,c[0]);
    std::cout<<",\""<<src[i]<<"/"<<sub[j]<<"\":["<<c[0]<<','<<c[1]/n<<','<<c[2]/n<<','<<c[3]/n<<','<<c[4]/n<<"]";
  }
  std::cout<<",\"cells\":\"[n, bomb LL B7, bomb LL injected+constrained, rank LL B7, rank LL injected]\"}"<<std::endl;
  return 0;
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
  const C1w a{fp,champ,net};
  expect_value(a.options.cap==1496,"HV5 cap");
  const std::string stage=argv[1];
  if (stage=="parity" && argc==6) return parity(panel,a,Chooser4(panel,argv[4]),argv[5]);
  if (stage=="xcheck" && argc==4) return xcheck(panel,a);
  if (stage=="self" && argc==14) {
    const SelfCfg c{std::stoi(argv[9]),std::stoi(argv[10]),std::stoi(argv[11]),std::stoi(argv[12]),
                    std::stoull(argv[13])};
    return self(panel,a,Chooser4(panel,argv[4]),std::stoi(argv[5]),std::stoi(argv[6]),std::stoi(argv[7]),argv[8],c);
  }
  if (stage=="pacgate" && argc==5) {  // PAC offline gate on j1 decisions (no games): <arm 1|5>
    Principles pr; pr.mask=std::stoi(argv[4]); pr.flag_exception=true;
    expect_value(pr.mask==1 || pr.mask==5,"PAC arm");
    struct GR { long long n=0,changed=0,hv8_mh=0,pac_mh=0,flag_block=0,illegal=0; double ms_a=0,ms_b=0; };
    const auto rows=parallel<GR>(400,[&](int i) {
      GR r;
      const auto game=read_game("fw1",Rec::path("j1",20000+i*9));
      int8_t ranks[kSeats][kPiecesPerSeat];
      const auto dl=panel.deal(game.split,game.index);
      for (int s2=0;s2<kSeats;++s2) {
        if (game.ids[s2]<0) std::copy(dl.ranks[s2],dl.ranks[s2]+kPiecesPerSeat,ranks[s2]);
        else std::copy(panel.rows[game.ids[s2]].begin(),panel.rows[game.ids[s2]].end(),ranks[s2]);
      }
      State s;
      init_state(s,ranks,dl.first,panel.cfg.rules);
      std::vector<View> seats; seats.reserve(4);
      for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
      Move last[kSeats]{}; bool has_last[kSeats]{};
      for (size_t k=0;k<game.moves.size() && s.result==Result::Ongoing;++k) {
        const int v=s.to_move;
        if (k%7==0 && s.ply<80) {
          Position p; a.root(seats[v],p);
          const auto t0=Clock::now();
          c1w::Search base{a.fp.policy.cfg,a.options,v,team_of(v),true,&a.term}; base.direct=&a.direct;
          const auto x=base.choose(p); r.ms_a+=hv::ms(t0);
          const auto t1=Clock::now();
          PSearch ps{{a.fp.policy.cfg,a.options,v,team_of(v),true,&a.term}};
          ps.direct=&a.direct; ps.pr=&pr; ps.last=has_last[v] ? &last[v] : nullptr;
          const auto y=ps.choose(p); r.ms_b+=hv::ms(t1);
          ++r.n; r.changed+=!(x.move==y.move); r.illegal+=!is_legal(s,y.move);
          const auto mh=[&](const Move& m) {
            const int tg=s.seat_at[m.to];
            return s.rank_at[m.from]==Marshal && tg>=0 && team_of(tg)!=team_of(v) && seats[v].history.view.rank_at(m.to)==Unknown && s.ply<60;
          };
          r.hv8_mh+=mh(x.move); r.pac_mh+=mh(y.move);
          const int tg=s.seat_at[x.move.to];
          r.flag_block+=tg>=0 && team_of(tg)!=team_of(v) && s.rank_at[x.move.to]==Flag && !(x.move==y.move);  // referee check only
        }
        const auto m=game.moves[k];
        const bool quiet=s.seat_at[m.to]<0;
        const auto e=step(s,m,panel.cfg.rules);
        if (quiet) { last[v]=m; has_last[v]=true; } else has_last[v]=false;
        for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(true)),m,e.outcome,a.fp.policy);
      }
      return r;
    });
    GR t; for (const auto& r:rows) { t.n+=r.n; t.changed+=r.changed; t.hv8_mh+=r.hv8_mh; t.pac_mh+=r.pac_mh; t.flag_block+=r.flag_block; t.illegal+=r.illegal; t.ms_a+=r.ms_a; t.ms_b+=r.ms_b; }
    std::cout<<std::setprecision(6)<<"{\"stage\":\"pacgate\",\"arm\":"<<pr.mask<<",\"decisions\":"<<t.n<<",\"changed\":"<<t.changed
      <<",\"illegal\":"<<t.illegal<<",\"true_flag_captures_blocked\":"<<t.flag_block<<",\"marshal_hidden_attacks_before60_hv8\":"<<t.hv8_mh
      <<",\"pac\":"<<t.pac_mh<<",\"ms_ratio\":"<<t.ms_b/t.ms_a<<"}"<<std::endl;
    return 0;
  }
  if (stage=="pac" && argc==9) {  // pac <chosen> <arm 1|5> <split> <start> <pairs>  (tests/pac/prereg.json)
    Principles pr; pr.mask=std::stoi(argv[5]); pr.flag_exception=true;
    const int split=std::stoi(argv[6]),start=std::stoi(argv[7]),pairs=std::stoi(argv[8]);
    const bool scr=split==1 && pairs==150 && ((pr.mask==1 && (start==22450 || start==22600 || start==22750)) ||
                                              (pr.mask==5 && (start==22900 || start==23050 || start==23200)));
    const bool con=split==2 && pairs==450 && ((pr.mask==1 && start==11350) || (pr.mask==5 && start==11800));
    expect_value(scr || con,"PAC registered block");
    const Chooser4 ch(panel,argv[4]);
    const auto games=parallel<PGame>(2*pairs,[&](int i){return principle_game(panel,ch,a,pr,split,start+i/2,i%2);});
    for (int i=0;i<2*pairs;++i) {
      const auto& g=games[i];
      std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<start+i/2<<",\"swap\":"<<i%2
        <<",\"arm\":\"PAC-"<<(pr.mask==1 ? "M" : "MP")<<"\",\"result\":"<<g.result<<",\"units\":"<<g.units<<",\"plies\":"<<g.plies
        <<",\"active\":"<<g.active<<",\"decisions\":"<<g.decisions<<",\"a\":"; g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
    }
    return 0;
  }
  if (stage=="principle" && argc==9) {  // principle <chosen> <mask> <split> <start> <pairs>  (PA1 diagnosis)
    Principles pr; pr.mask=std::stoi(argv[5]);
    const int split=std::stoi(argv[6]),start=std::stoi(argv[7]),pairs=std::stoi(argv[8]);
    expect_value(split==1 && pairs==150 && start>=21100 && start+pairs<=21850 && pr.mask>0 && pr.mask<16,"PA1 dev range");
    const Chooser4 ch(panel,argv[4]);
    const auto games=parallel<PGame>(2*pairs,[&](int i){return principle_game(panel,ch,a,pr,split,start+i/2,i%2);});
    for (int i=0;i<2*pairs;++i) {
      const auto& g=games[i];
      std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<start+i/2<<",\"swap\":"<<i%2
        <<",\"mask\":"<<pr.mask<<",\"result\":"<<g.result<<",\"units\":"<<g.units<<",\"plies\":"<<g.plies
        <<",\"active\":"<<g.active<<",\"decisions\":"<<g.decisions<<",\"a\":"; g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
    }
    return 0;
  }
  if (stage=="kplay" && argc==9) {
    const int k=std::stoi(argv[5]),split=std::stoi(argv[6]),start=std::stoi(argv[7]),pairs=std::stoi(argv[8]);
    const bool diag=split==1 && pairs==150 && ((k==1560 && start==19600) || (k==728 && start==19750) || (k==2080 && start==19900));
    const bool screen=k==1560 && ((split==1 && pairs==150 && (start==20050 || start==20200 || start==20350)) ||
                                  (split==2 && pairs==450 && start==10900));  // tests/k1/prereg.json
    expect_value(diag || screen,"K1 registered block");
    const Chooser4 ch(panel,argv[4]);
    const c1w::Direct dk(reg::kModel,reg::kForm,reg::kA,reg::kB,k);
    expect_value(dk.model.fingerprint==reg::kFingerprint,"registered model");
    const auto games=parallel<OGame>(2*pairs,[&](int i){return k_game(panel,ch,a,dk,split,start+i/2,i%2);});
    for (int i=0;i<2*pairs;++i) {
      const auto& g=games[i];
      std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<start+i/2<<",\"swap\":"<<i%2
        <<",\"k_centi\":"<<k<<",\"result\":"<<g.result<<",\"units\":"<<g.units<<",\"plies\":"<<g.plies
        <<",\"a\":"; g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
    }
    return 0;
  }
  if (stage=="flagdebug" && argc==5) {
    const Chooser4 ch(panel,argv[4]);
    long long tot[6]{};
    for (int i=0;i<4;++i) { oracle_game(panel,ch,a,1,19300+i,0); for (int k=0;k<6;++k) tot[k]+=fh_stats[k]; std::fill(fh_stats,fh_stats+6,0); }
    std::cout<<"{\"decisions\":"<<tot[0]<<",\"enemy_checks\":"<<tot[1]<<",\"hq_not_own\":"<<tot[2]<<",\"hq_visible\":"<<tot[3]<<",\"constrain_fail\":"<<tot[4]<<",\"injected\":"<<tot[5]<<"}"<<std::endl;
    return 0;
  }
  if (stage=="bombcap" && argc==9) {  // N70 node sweep: arm 0 = bomb oracle, -2 = plain HV8, at node cap `cap`
    const int arm=std::stoi(argv[5]),cap=std::stoi(argv[6]),start=std::stoi(argv[7]),pairs=std::stoi(argv[8]);
    const bool ok=pairs==150 && ((arm==0 && ((cap==750 && start==21850) || (cap==3000 && start==22000) || (cap==6000 && start==22150))) ||
                                 (arm==-2 && cap==6000 && start==22300));
    expect_value(ok,"N70 registered diagnosis block");
    const Chooser4 ch(panel,argv[4]);
    const auto games=parallel<OGame>(2*pairs,[&](int i){ g_oracle_cap=cap; return oracle_game(panel,ch,a,1,start+i/2,i%2,arm); });
    for (int i=0;i<2*pairs;++i) {
      const auto& g=games[i];
      std::cout<<std::setprecision(12)<<"{\"split\":1,\"pair\":"<<start+i/2<<",\"swap\":"<<i%2<<",\"arm\":"<<arm<<",\"cap\":"<<cap
        <<",\"result\":"<<g.result<<",\"units\":"<<g.units<<",\"plies\":"<<g.plies<<",\"injected\":"<<g.injected
        <<",\"a\":"; g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
    }
    return 0;
  }
  if (stage=="bombarm" && argc==9) {  // BO2 arms (tests: BACKLOG BO2), diagnosis only
    const int arm=std::stoi(argv[5]),split=std::stoi(argv[6]),start=std::stoi(argv[7]),pairs=std::stoi(argv[8]);
    expect_value(split==1 && pairs==150 && ((arm==1 && start==20650) || (arm==2 && start==20800) || (arm==3 && start==20950)),
                 "BO2 registered diagnosis block");
    const Chooser4 ch(panel,argv[4]);
    const auto games=parallel<OGame>(2*pairs,[&](int i){return oracle_game(panel,ch,a,split,start+i/2,i%2,arm);});
    for (int i=0;i<2*pairs;++i) {
      const auto& g=games[i];
      std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<start+i/2<<",\"swap\":"<<i%2
        <<",\"arm\":"<<arm<<",\"result\":"<<g.result<<",\"units\":"<<g.units<<",\"plies\":"<<g.plies
        <<",\"injected\":"<<g.injected<<",\"a\":"; g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
    }
    return 0;
  }
  if (stage=="bomboracle" && argc==8) {
    const int split=std::stoi(argv[5]),start=std::stoi(argv[6]),pairs=std::stoi(argv[7]);
    expect_value(split==1 && start==20500 && pairs==150,"BO1 registered diagnosis block");
    const Chooser4 ch(panel,argv[4]);
    const auto games=parallel<OGame>(2*pairs,[&](int i){return oracle_game(panel,ch,a,split,start+i/2,i%2,0);});
    for (int i=0;i<2*pairs;++i) {
      const auto& g=games[i];
      std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<start+i/2<<",\"swap\":"<<i%2
        <<",\"arm\":\"bomb_oracle\",\"result\":"<<g.result<<",\"units\":"<<g.units<<",\"plies\":"<<g.plies
        <<",\"injected\":"<<g.injected<<",\"a\":"; g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
    }
    return 0;
  }
  if (stage=="flagoracle" && argc==8) {
    const int split=std::stoi(argv[5]),start=std::stoi(argv[6]),pairs=std::stoi(argv[7]);
    expect_value(split==1 && start==19450 && pairs==150,"FH1 registered diagnosis block");
    const Chooser4 ch(panel,argv[4]);
    const auto games=parallel<OGame>(2*pairs,[&](int i){return oracle_game(panel,ch,a,split,start+i/2,i%2);});
    for (int i=0;i<2*pairs;++i) {
      const auto& g=games[i];
      std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<start+i/2<<",\"swap\":"<<i%2
        <<",\"arm\":\"flag_oracle\",\"result\":"<<g.result<<",\"units\":"<<g.units<<",\"plies\":"<<g.plies
        <<",\"injected\":"<<g.injected<<",\"a\":"; g.a.emit(); std::cout<<",\"b\":"; g.b.emit(); std::cout<<"}\n";
    }
    return 0;
  }
  if (stage=="league" && (argc==9 || argc==10))  // league <chosen> <begin> <count> <dir> <seed> [<league.json>]
    return ext::league(panel,a,ext::Config::load("tests/ext/config.json"),
                       ext::LeagueCfg::load(argc==10 ? argv[9] : "tests/ext/league.json"),
                       argv[4],std::stoi(argv[5]),std::stoi(argv[6]),argv[7],std::stoull(argv[8]));
  if (stage=="serve" && argc==4)  // serve (P0b DeepJunqi bridge; tests/p0b/serve.h line protocol on stdin)
    return ext::serve(panel,a,ext::Config::load("tests/ext/config.json"));
  if (stage=="extiso" && argc==4) return ext::extiso(panel,a,ext::Config::load("tests/ext/config.json"));
  if (stage=="yard" && argc==11)  // yard <chosen> <cand> <opp> <split> <start> <pairs> <library|chooser> (EXT1a)
    return ext::yard(panel,a,ext::Config::load("tests/ext/config.json"),argv[4],std::stoi(argv[5]),std::stoi(argv[6]),
                     std::stoi(argv[7]),std::stoi(argv[8]),std::stoi(argv[9]),argv[10]);
  if (stage=="drops" && argc==5) return drops_audit(panel,a,argv[4]);
  if (stage=="events" && argc==5) return events_audit(panel,a,argv[4]);
  if (stage=="cands" && argc==7) return cands_audit(panel,a,argv[4],std::stoi(argv[5]),std::stoi(argv[6]));
  if (stage=="belief" && argc==6) return belief_audit(panel,a,std::stoi(argv[4]),argv[5]);
  if (stage=="bombinject" && argc==7) return bomb_inject(panel,a,argv[4],std::stoi(argv[5]),argv[6]);
  if (stage=="bombrows" && argc==7) return bomb_rows(panel,a,argv[4],std::stoi(argv[5]),argv[6]);
  if (stage=="extract" && argc>=7) {
    std::vector<std::string> specs(argv+6,argv+argc);
    return extract_all(panel,a,argv[4],std::stoi(argv[5]),specs);
  }
  throw std::runtime_error("unknown stage or arguments");
}
} // namespace b7

int main(int argc,char** argv) {
  try { return b7::entry(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
