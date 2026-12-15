#pragma once
#include "visible_terminal.h"
#include "config.h"
#include "../core/layout.h"
#include "../core/expect.h"
#include <sstream>
#include <filesystem>
#include <iomanip>
#include <algorithm>
#include <array>
#include <bitset>
#include <vector>
namespace jq::v5 {
namespace detail {
struct Config {
  std::array<double,RankCount> values;
  std::array<double,3> proximity;
  double advance, strong, threat, terminal, ply_cost;
  int distance_decay, table_bits, quiet_depth, max_depth, nodes;
  std::string library;
};
inline Config parse_config(const Json& j) {
  const auto number = [&](const char* key,int low,int high) {
    const int n=j.at(key).integer();
    expect_value(n>=low && n<=high,"invalid V5 search parameter");
    return n;
  };
  auto scaled = [](const Json& value) { return value.integer()/100.0; };
  Config c{};
  expect_value(j.at("schema").str()=="JQV50001","unsupported V5 config");
  const auto& values=j.at("piece_values_centi");
  const auto& proximity=j.at("flag_proximity_centi");
  expect_value(values.array.size()==c.values.size() && proximity.array.size()==c.proximity.size(),"invalid V5 evaluation vector");
  std::transform(values.array.begin(),values.array.end(),c.values.begin(),scaled);
  std::transform(proximity.array.begin(),proximity.array.end(),c.proximity.begin(),scaled);
  c.advance=scaled(j.at("advance_centi")); c.strong=scaled(j.at("strong_multiplier_centi"));
  c.threat=scaled(j.at("threat_centi")); c.terminal=scaled(j.at("terminal_centi"));
  c.ply_cost=scaled(j.at("terminal_ply_centi")); c.distance_decay=number("distance_decay",1,kNodes);
  c.table_bits=number("table_bits",1,22); c.quiet_depth=number("quiet_depth",1,32);
  c.max_depth=number("max_depth",1,63); c.nodes=number("nodes",1,20000000);
  c.library=j.at("layout_library").str();
  expect_value(!c.library.empty(),"missing V5 layout library");
  return c;
}
inline int team_sign(int seat,int team) { return team_of(seat)==team ? 1 : -1; }
// Moves needed on an empty board: one road step, or one straight railway run (engineer: any connected railway path).
struct MoveDist {
  std::array<std::array<uint8_t,kNodes>,kNodes> piece{}, engineer{};
  static void bfs(std::array<std::array<uint8_t,kNodes>,kNodes>& d,const std::vector<std::vector<int>>& next) {
    for (int a=0;a<kNodes;++a) {
      d[a].fill(99); d[a][a]=0; std::vector<int> q{a};
      for (size_t i=0;i<q.size();++i) for (int n:next[q[i]]) if (d[a][n]==99) { d[a][n]=uint8_t(d[a][q[i]]+1); q.push_back(n); }
    }
  }
  MoveDist() {
    const auto& b=Board::get();
    std::vector<std::vector<int>> np(kNodes), ne(kNodes);
    for (int a=0;a<kNodes;++a) {
      for (int n:b.road(a)) { np[a].push_back(n); ne[a].push_back(n); }
      if (!b.node(a).rail) continue;
      for (const RailRef& ref:b.rail_refs(a)) for (int n:b.line(ref.line)) if (n!=a) np[a].push_back(n);
      std::vector<int> stack{a}; std::vector<bool> seen(kNodes,false); seen[a]=true;
      while (!stack.empty()) { int c=stack.back(); stack.pop_back();
        for (int n:b.rail_adj(c)) if (!seen[n]) { seen[n]=true; ne[a].push_back(n); stack.push_back(n); } }
    }
    bfs(piece,np); bfs(engineer,ne);
  }
};
inline const MoveDist& move_dist() { static const MoveDist x; return x; }

using Flags=std::array<int,kSeats>;
inline Flags flags(const State& s) {
  Flags f{-1,-1,-1,-1};
  for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0 && s.rank_at[n]==Flag) f[s.seat_at[n]]=n;
  return f;
}

// Walk back from each flag to the first blockers. Core generation checks turns,
// camps and straight-line reachability for rail sources. HQ flags have road entrances only.
inline std::array<int,kSeats> reverse_hits(const State& s,const Flags& flag) {
  std::array<int,kSeats> hits{};
  const auto& b=Board::get();
  for (int target:flag) if (target>=0) {
    std::bitset<kNodes> tried;
    auto inspect=[&](int from,bool road) {
      if (tried.test(from)) return;
      tried.set(from);
      const int e=s.seat_at[from];
      if (e<0 || s.out[e] || !can_leave_node(s.rank_at[from],from) || !can_enter(StateView{s},e,target)) return;
      if (road) { ++hits[e]; return; }
      std::vector<Move> legal;
      gen_piece_moves(StateView{s},e,from,legal);
      for (auto m:legal) if (m.to==target) ++hits[e];
    };
    for (int n:b.road(target)) inspect(n,true);
    if (!b.node(target).rail) continue;
    std::array<int,kNodes> queue{target};
    std::bitset<kNodes> seen; seen.set(target);
    int count=1;
    for (int i=0;i<count;++i) for (int n:b.rail_adj(queue[i])) if (!seen.test(n)) {
      seen.set(n);
      if (s.seat_at[n]<0) queue[count++]=n;
      else inspect(n,false);
    }
  }
  return hits;
}

// A live flag cannot move. Each side has only four combinations of remaining enemy flags.
struct Nearest {
  Flags root{};
  uint8_t distance[2][4][2][kNodes];
  void prepare(const State& s) {
    root=flags(s);
    const auto& M=move_dist();
    for (int side=0;side<2;++side) for (int mask=0;mask<4;++mask)
      for (int eng=0;eng<2;++eng) for (int n=0;n<kNodes;++n) {
        auto& d=distance[side][mask][eng][n]; d=99;
        for (int i=0;i<2;++i) {
          const int target=root[(1-side)+2*i];
          if (target>=0 && (mask&(1<<i))) {
            const auto v=eng ? M.engineer[n][target] : M.piece[n][target];
            d=std::min(d,v);
          }
        }
      }
  }
  const uint8_t (*for_team(const Flags& live,int side) const)[kNodes] {
    const int foe=1-side;
    return distance[side][int(live[foe]>=0)+2*int(live[foe+2]>=0)];
  }
};

inline double evaluate(const State& s,int team,const Config& cfg,bool zero,const Nearest& lookup) {
  if (s.result==Result::Team0Wins) return (team==0 ? 1 : -1)*(cfg.terminal-s.ply*cfg.ply_cost);
  if (s.result==Result::Team1Wins) return (team==1 ? 1 : -1)*(cfg.terminal-s.ply*cfg.ply_cost);
  if (s.result!=Result::Ongoing || zero) return 0.0;
  auto flag=lookup.root;
  // A profile may remove a flag without eliminating its seat.
  for (int e=0;e<kSeats;++e)
    if (s.out[e] || (flag[e]>=0 && s.rank_at[flag[e]]!=Flag)) flag[e]=-1;
  const uint8_t (*rays[2])[kNodes]={lookup.for_team(flag,0),lookup.for_team(flag,1)};
  double score=0;
  for (int n=0;n<kNodes;++n) {
    const int seat=s.seat_at[n]; if (seat<0) continue;
    const int rank=s.rank_at[n], sign=team_sign(seat,team);
    score+=sign*cfg.values[rank];
    if (rank<Bomb) continue;  // flag and mines do not move
    const int nearest=rays[team_of(seat)][rank==Engineer][n];
    if (nearest<99) {
      score+=sign*cfg.advance*std::max(0,cfg.distance_decay-nearest);
      const double w=nearest<=3 ? cfg.proximity[std::max(0,nearest-1)] : 0.0;
      score+=sign*w*(rank>=Regiment ? cfg.strong : 1.0);
    }
  }
  const auto hits=reverse_hits(s,flag);
  for (int e=0;e<kSeats;++e) for (int i=0;i<hits[e];++i) score+=team_sign(e,team)*cfg.threat;
  return score;
}
inline double evaluate(const State& s,int team,const Config& cfg,bool zero) {
  Nearest lookup;
  lookup.prepare(s);
  return evaluate(s,team,cfg,zero,lookup);
}

// Reusable storage for each live ply. No rules or position-dependent move shortcuts here.
struct Pieces {
  std::array<std::array<uint8_t,kPiecesPerSeat>,kSeats> at{};
  std::array<int,kSeats> count{};
  void reset(const State& s) {
    count.fill(0);
    for (int n=0;n<kNodes;++n) if (s.seat_at[n]>=0) {
      const int e=s.seat_at[n];
      at[e][count[e]++]=uint8_t(n);
    }
  }
  void erase(int seat,int n) {
    if (seat<0) return;
    auto begin=at[seat].begin(),end=begin+count[seat];
    auto it=std::lower_bound(begin,end,n);
    expect_value(it!=end && *it==n,"piece index mismatch");
    std::move(it+1,end,it); --count[seat];
  }
  void update(const State& s,Move m,const State& c) {
    erase(s.seat_at[m.from],m.from);
    erase(s.seat_at[m.to],m.to);
    const int e=c.seat_at[m.to];
    if (e>=0) {
      auto begin=at[e].begin(),end=begin+count[e];
      auto it=std::lower_bound(begin,end,m.to);
      std::move_backward(it,end,end+1); *it=m.to; ++count[e];
    }
    for (int seat=0;seat<kSeats;++seat) if (c.out[seat]) count[seat]=0;
  }
  void generate(const State& s,std::vector<Move>& moves) const {
    moves.clear();
    for (int i=0;i<count[s.to_move];++i)
      gen_piece_moves(StateView{s},s.to_move,at[s.to_move][i],moves);
  }
};
struct Buffers {
  // One slot for the root and each permitted regular or capture ply.
  static constexpr int slots=1+63+32;
  std::array<Pieces,slots> pieces{};
  std::array<std::vector<Move>,slots> lists;
  std::array<double,kPiecesPerSeat*kNodes> keys{};
  std::vector<Move> scratch;
  Buffers() {
    scratch.reserve(kNodes);
    for (auto& list:lists) list.reserve(keys.size());
  }
  template<class Key>
  void order(std::vector<Move>& list,Key key) {
    for (size_t i=0;i<list.size();++i) {
      const auto m=list[i]; const double k=key(m);
      auto j=i;
      while (j && keys[j-1]<k) { keys[j]=keys[j-1]; list[j]=list[j-1]; --j; }
      keys[j]=k; list[j]=m;
    }
  }
};
struct OutOfNodes {};
struct TTE { uint64_t key=0; uint32_t gen=0; float v=0; int8_t depth=-1; uint8_t flag=0, from=255, to=255; };
enum : uint8_t { Exact=0, Lower=1, Upper=2 };
struct Table {
  std::vector<TTE> entries;
  uint32_t generation=0;
};
}  // namespace detail
using Config=detail::Config;
inline Config load(const char* file) { return detail::parse_config(parse_json(read_text(file))); }
struct Choice { Move move; int depth=0, nodes=0; double value=0; };
namespace detail {
struct Search {
  const Rules& rules; int nodes=0, limit; const Config& cfg; Table& table; bool zero; Buffers& ws;
  Nearest lookup{};
  int root_ply=0;
  Move killer[64][2]{};
  int history[kNodes][kNodes]{};
  void tick() { if (nodes==limit) throw OutOfNodes{}; ++nodes; }

  bool winning_capture(const State& s,Move m) const {
    if (s.seat_at[m.to]<0) return false;
    const auto r=resolve(s.rank_at[m.from],s.rank_at[m.to],rules);
    return r==Outcome::AttackerWins || r==Outcome::BothRemoved;
  }
  // hash move, winning/even captures (MVV-LVA), killers, quiet moves by history, losing attacks last
  int priority(const State& s,int ply,Move hash_move,Move m) const {
    if (m==hash_move) return 1<<30;
    if (s.seat_at[m.to]>=0) return winning_capture(s,m) ?
      (1<<28)+int(cfg.values[s.rank_at[m.to]]*10)*64-int(cfg.values[s.rank_at[m.from]]*10)
      : -(1<<20)+int(cfg.values[s.rank_at[m.to]]*10);
    if (ply<64 && m==killer[ply][0]) return 1<<27;
    if (ply<64 && m==killer[ply][1]) return (1<<27)-1;
    return std::min(history[m.from][m.to],1<<26);
  }
  const std::vector<Move>& choices(const State& s,Move hint,bool captures) {
    const int ply=s.ply-root_ply;
    auto& moves=ws.lists[ply];
    const auto& index=ws.pieces[ply];
    if (captures) {
      moves.clear();
      for (int i=0;i<index.count[s.to_move];++i) {
        ws.scratch.clear();
        gen_piece_moves(StateView{s},s.to_move,index.at[s.to_move][i],ws.scratch);
        for (auto m:ws.scratch) if (winning_capture(s,m)) moves.push_back(m);
      }
    } else index.generate(s,moves);
    ws.order(moves,[&](Move m)->double {
      if (captures) return cfg.values[s.rank_at[m.to]]*10-cfg.values[s.rank_at[m.from]];
      return priority(s,ply,hint,m);
    });
    return moves;
  }
  void child(const State& s,Move m,State& c) {
    tick();
    c=s; step(c,m,rules);
    const int i=s.ply-root_ply;
    ws.pieces[i+1]=ws.pieces[i];
    ws.pieces[i+1].update(s,m,c);
  }
  double quiesce(const State& s,double alpha,double beta,int qdepth) {
    if (s.result!=Result::Ongoing) return evaluate(s,team_of(s.to_move),cfg,zero,lookup);
    const double stand=evaluate(s,team_of(s.to_move),cfg,zero,lookup);
    if (stand>=beta || qdepth==0) return stand;
    alpha=std::max(alpha,stand);
    for (auto m:choices(s,Move{},true)) {
      State c; child(s,m,c);
      const bool same=team_of(c.to_move)==team_of(s.to_move) || c.result!=Result::Ongoing;
      const double v=c.result!=Result::Ongoing ? evaluate(c,team_of(s.to_move),cfg,zero,lookup)
                    : same ? quiesce(c,alpha,beta,qdepth-1) : -quiesce(c,-beta,-alpha,qdepth-1);
      if (v>=beta) return v;
      alpha=std::max(alpha,v);
    }
    return alpha;
  }
  double negamax(const State& s,int depth,int ply,double alpha,double beta,Move* best) {
    if (s.result!=Result::Ongoing) return evaluate(s,team_of(s.to_move),cfg,zero,lookup);
    if (depth==0) return quiesce(s,alpha,beta,cfg.quiet_depth);
    const uint64_t key=state_hash(s);
    TTE& e=table.entries[key&(table.entries.size()-1)];
    Move hash_move{}; hash_move.from=255; hash_move.to=255;
    const double alpha0=alpha;
    if (e.key==key && e.gen==table.generation) {
      hash_move.from=e.from; hash_move.to=e.to;
      if (!best && e.depth>=depth) {
        if (e.flag==Exact) return e.v;
        if (e.flag==Lower) alpha=std::max(alpha,double(e.v));
        else beta=std::min(beta,double(e.v));
        if (alpha>=beta) return e.v;
      }
    }
    double bestv=-1e9; Move bm=hash_move;
    for (auto m:choices(s,hash_move,false)) {
      State c; child(s,m,c);
      const bool same=team_of(c.to_move)==team_of(s.to_move);
      const double v=c.result!=Result::Ongoing ? evaluate(c,team_of(s.to_move),cfg,zero,lookup)
                    : same ? negamax(c,depth-1,ply+1,alpha,beta,nullptr)
                           : -negamax(c,depth-1,ply+1,-beta,-alpha,nullptr);
      if (v>bestv) { bestv=v; bm=m; if (best) *best=m; }
      alpha=std::max(alpha,v);
      if (alpha>=beta) {
        if (s.seat_at[m.to]<0 && ply<64 && !(m==killer[ply][0])) { killer[ply][1]=killer[ply][0]; killer[ply][0]=m; }
        if (s.seat_at[m.to]<0) history[m.from][m.to]+=depth*depth;
        break;
      }
    }
    e.key=key; e.gen=table.generation; e.v=float(bestv); e.depth=int8_t(depth); e.from=bm.from; e.to=bm.to;
    e.flag=bestv<=alpha0 ? Upper : bestv>=beta ? Lower : Exact;
    return bestv;
  }
  Choice choose(const State& s) {
    root_ply=s.ply;
    lookup.prepare(s);
    auto& legal=ws.lists[0];
    ws.pieces[0].reset(s);
    ws.pieces[0].generate(s,legal);
    expect_value(!legal.empty(),"V5 root has no legal move");
    Choice result{legal.front()};
    for (int depth=1;depth<=cfg.max_depth;++depth) {
      Move move=result.move;
      try {
        const double value=negamax(s,depth,0,-1e9,1e9,&move);
        result={move,depth,nodes,value};
      } catch (const OutOfNodes&) { break; }
    }
    result.nodes=nodes;
    return result;
  }
};
}  // namespace detail
inline Choice choose(const Observation& view,const Rules& rules,const Config& cfg,bool zero=false) {
  const auto root=visible_terminal_board(view);
  expect_value(root && view.match==MatchKind::FourSeats,"V5 requires four-seat full observations");
  static thread_local detail::Table table;
  const size_t size=size_t(1)<<cfg.table_bits;
  if (table.entries.size()!=size || ++table.generation==0) {
    table.entries.assign(size,{});
    table.generation=1;
  }
  static thread_local detail::Buffers ws;
  detail::Search search{rules,0,cfg.nodes,cfg,table,zero,ws};
  return search.choose(*root);
}

struct Deal {
  int8_t ranks[kSeats][kPiecesPerSeat]{};
  int first=0;
  std::array<int,kSeats> indices{};
};
inline Deal deal(const std::string& path,uint64_t seed,const Rules& rules) {
  using Layout=std::array<int8_t,kPiecesPerSeat>;
  std::vector<std::pair<int,Layout>> valid;
  std::ifstream in(path);
  expect_value(bool(in),"cannot read V5 layout library");
  int index=0;
  for (std::string line;std::getline(in,line);++index) {
    std::istringstream row(line); int8_t layout[kPiecesPerSeat]{}; int n=0, rank;
    while (n<kPiecesPerSeat && row>>rank && rank>=Flag && rank<RankCount) layout[n++]=int8_t(rank);
    if (n!=kPiecesPerSeat || !valid_layout(layout)) continue;
    valid.emplace_back(index,Layout{});
    std::copy_n(layout,kPiecesPerSeat,valid.back().second.begin());
  }
  expect_value(in.eof() && valid.size()>=kSeats,"V5 layout library has too few valid rows");
  Rng rng(seed); Deal result;
  for (int seat=0;seat<kSeats;++seat) {
    size_t pick;
    const auto end=result.indices.begin()+seat;
    do { pick=size_t(rng.below(int(valid.size()))); }
    while (std::find(result.indices.begin(),end,valid[pick].first)!=end);
    result.indices[seat]=valid[pick].first;
    std::copy(valid[pick].second.begin(),valid[pick].second.end(),result.ranks[seat]);
  }
  result.first=rules.random_first_seat ? int(rng.below(kSeats)) : 0;
  return result;
}
inline void root_json(std::ostream& out,int ply,int actor,const Choice& choice) {
  out<<"{\"ply\":"<<ply<<",\"actor\":"<<actor<<",\"depth\":"<<choice.depth
     <<",\"nodes\":"<<choice.nodes<<",\"move\":["<<int(choice.move.from)<<','<<int(choice.move.to)<<"],\"root_value\":";
  if (choice.depth) out<<std::setprecision(17)<<choice.value;
  else out<<"null";
  out<<'}';
}
struct Simulation {
  static Simulation parse(int& argc,char** argv,bool full) {
    Simulation s;
    if (argc<8) return s;
    const std::string_view flag=argv[argc-2];
    if (flag!="--v5-team0" && flag!="--v5-team1") return s;
    expect_value(full,"V5 requires simulate-full");
    const auto body=read_text(argv[argc-1]);
    s.team=flag.back()-'0'; s.cfg=detail::parse_config(parse_json(body)); argc-=2;
    s.cfg_hash=fnv1a(body.data(),body.size());
    return s;
  }
  int team=-1;
  Config cfg{};
  uint64_t cfg_hash=0;
  std::ofstream trace;
  void open(const std::string& replay,uint64_t seed,const Rules& rules,const std::string& observation,const Deal& opening) {
    const auto sidecar=replay+".v5.jsonl";
    expect_value(!std::filesystem::exists(sidecar),"V5 root trace output exists");
    trace.open(sidecar,std::ios::binary);
    expect_value(bool(trace),"cannot create V5 root trace");
    trace<<"{\"schema\":\"JQV5ROOT1\",\"engine\":\"junqi-mvp-1\",\"seed\":\""<<seed
         <<"\",\"team\":"<<team<<",\"first\":"<<opening.first<<",\"layouts\":";
    array_json(trace,opening.indices.data(),kSeats);
    trace<<",\"rules_hash\":\""<<rules_hash(rules)<<"\",\"observation_hash\":\""
         <<fnv1a(observation.data(),observation.size())<<"\",\"config_hash\":\""<<cfg_hash<<"\"}\n";
  }
  void select(const Observation& view,const Rules& rules,Move& move,bool& chosen) {
    if (team_of(view.turn)!=team) {
      if (chosen) { root_json(trace,view.ply,view.turn,{move}); trace<<'\n'; }
      return;
    }
    const auto choice=choose(view,rules,cfg);
    root_json(trace,view.ply,view.turn,choice); trace<<'\n';
    move=choice.move; chosen=true;
  }
};
}  // namespace jq::v5
