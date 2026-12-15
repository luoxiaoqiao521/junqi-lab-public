// V5rt and its V4 control, adapted from the frozen local arena prototype.
// Both share the evaluation loop and the runner, V4 also serves as the independent horizon judge.
#pragma once
#include "hotspots.h"
#include "profile.h"
#include "policy.h"
#include "outcome.h"
namespace forge {
struct Dist {
  std::array<std::array<uint8_t,kNodes>,kNodes> d{};
  Dist() {
    for (int a=0;a<kNodes;++a) {
      d[a].fill(99); d[a][a]=0;
      std::vector<int> q{a};
      for (size_t i=0;i<q.size();++i)
        for (int n:Board::get().road(q[i])) if (d[a][n]==99) { d[a][n]=uint8_t(d[a][q[i]]+1); q.push_back(n); }
    }
  }
};
const Dist& dist() { static const Dist x; return x; }

int team_sign(int seat,int team) { return team_of(seat)==team ? 1 : -1; }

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
            const auto v=cfg.rail ? (eng ? M.engineer[n][target] : M.piece[n][target]) : dist().d[n][target];
            d=std::min(d,v);
          }
        }
      }
  }
  const uint8_t (*for_team(const State& s,int side) const)[kNodes] {
    const int foe=1-side;
    return distance[side][int(!s.out[foe])+2*int(!s.out[foe+2])];
  }
};

double evaluate(const State& s,int team,bool upgraded,bool reverse=false,const Nearest* lookup=nullptr) {
  if (s.result==Result::Team0Wins) return (team==0 ? 1 : -1)*(cfg.win-s.ply*cfg.ply_cost);
  if (s.result==Result::Team1Wins) return (team==1 ? 1 : -1)*(cfg.win-s.ply*cfg.ply_cost);
  if (s.result!=Result::Ongoing) return 0.0;
  const auto& D=dist().d;
  const auto& M=move_dist();
  auto flag=lookup ? lookup->root : flags(s);
  const uint8_t (*rays[2])[kNodes]{};
  if (lookup) {
    for (int e=0;e<kSeats;++e) if (s.out[e]) flag[e]=-1;
    for (int t=0;t<2;++t) rays[t]=lookup->for_team(s,t);
  }
  double score=0;
  for (int n=0;n<kNodes;++n) {
    const int seat=s.seat_at[n]; if (seat<0) continue;
    const int rank=s.rank_at[n], sign=team_sign(seat,team);
    score+=sign*cfg.value[rank];
    if (rank<Bomb) continue;  // flag and mines do not move
    int nearest=99;
    if (lookup) nearest=rays[team_of(seat)][rank==Engineer][n];
    else for (int e=0;e<kSeats;++e)
      if (team_of(e)!=team_of(seat) && flag[e]>=0 && !s.out[e]) {
        const int d=(upgraded && cfg.rail) ? (rank==Engineer ? M.engineer[n][flag[e]] : M.piece[n][flag[e]]) : D[n][flag[e]];
        nearest=std::min(nearest,d);
      }
    if (nearest<99) {
      score+=sign*cfg.advance*std::max(0,cfg.range-nearest);
      const double w=nearest<=3 ? cfg.pressure[std::max(1,nearest)-1] : 0.0;
      score+=sign*w*(rank>=Regiment ? cfg.heavy : 1.0);
    }
  }
  if (upgraded && cfg.threat && reverse) {
    const auto hits=reverse_hits(s,flag);
    for (int e=0;e<kSeats;++e) for (int i=0;i<hits[e];++i) score+=team_sign(e,team)*cfg.threat_w;
  } else if (upgraded && cfg.threat) {  // enemy pieces with a legal one-move hit on a live flag (blockers as on the board)
    std::vector<Move> mv;
    for (int e=0;e<kSeats;++e) {
      if (s.out[e]) continue;
      gen_moves(StateView{s},e,mv);
      for (auto m:mv) {
        const int victim=s.seat_at[m.to];
        if (victim>=0 && s.rank_at[m.to]==Flag && team_of(victim)!=team_of(e))
          score+=team_sign(victim,team)*(-cfg.threat_w);
      }
    }
  }
  return score;
}

struct OutOfNodes {};
struct TTE { uint64_t key=0; uint32_t gen=0; float v=0; int8_t depth=-1; uint8_t flag=0, from=255, to=255; };
enum : uint8_t { Exact=0, Lower=1, Upper=2 };
inline std::vector<TTE>& table() { static std::vector<TTE> t(size_t(1)<<20); return t; }
inline uint32_t& generation() { static uint32_t g=0; return g; }

struct V5 {
  const Rules& rules; uint64_t nodes=0, limit;
  Move killer[64][2]{};
  int history[kNodes][kNodes]{};
  int mask;
  bool verify;
  Buffers* ws;
  Nearest nearest;
  std::vector<Move> cuts;
  int root_ply=0;
  const double aspiration=pos(settings2(),"aspiration_cp")/100.;
  const int exchange=pos(settings2(),"exchange_plies",8);
  uint64_t triggers=0,comparisons=0;
  const int window=pos(options(),"clock_window"), discount=pos(options(),"clock_percent",100);
  const int extension=pos(options(),"extensions",4);
  V5(const Rules& r,uint64_t l,int bits=0,bool audit=false)
    : rules(r),limit(l),mask(bits),verify(audit),ws(bits&(G1|TakeOnly) ? &buffers() : nullptr) { ++generation(); }
  double leaf(const State& s,int team) {
    if ((mask&G7) && s.result==Result::Ongoing) {
      ++triggers;
      return outcome_features(s,team,nearest).value(fitted());
    }
    double score=profile.measure(Leaf,[&]{ return evaluate(s,team,true,(mask&G2)!=0,mask&LeafTable ? &nearest : nullptr); });
    if ((mask&(D1|D2)) && s.result==Result::Ongoing) {
      for (int e=0;e<kSeats;++e) if (!s.out[e]) {
        const auto risk=danger(s,e,nearest.root[e],mask,dist().d);
        if (risk>0) { ++triggers; score-=team_sign(e,team)*risk; }
      }
    }
    if (verify) {
      require(score==evaluate(s,team,true,mask!=G2),"acceleration changed evaluation");
      ++comparisons;
    }
    const int remaining=rules.no_progress_limit-s.no_progress;
    if (mask==G8 && s.result==Result::Ongoing && remaining<window && rules.no_progress_limit>0) {
      score*=1.-discount*.01*(window-remaining)/window;
      ++triggers;
    }
    return score;
  }
  int extend(const State& s,const State& child,int used) {
    if (!(mask&G4) || used>=extension || child.result!=Result::Ongoing) return 0;
    const auto after=reverse_hits(child,flags(child));
    const int us=s.to_move, ally=(us+2)%kSeats;
    if (!after[us] && !after[ally]) return 0;
    const auto before=reverse_hits(s,flags(s));
    if (after[us]<=before[us] && after[ally]<=before[ally]) return 0;
    ++triggers; return 1;
  }

  void tick() { if (++nodes>limit) throw OutOfNodes{}; }

  bool winning_capture(const State& s,Move m) const {
    if (s.seat_at[m.to]<0) return false;
    const auto r=resolve(s.rank_at[m.from],s.rank_at[m.to],rules);
    return r==Outcome::AttackerWins || r==Outcome::BothRemoved;
  }
  // hash move, winning/even captures (MVV-LVA), killers, quiet moves by history, losing attacks last
  int priority(const State& s,int ply,Move hash_move,Move m) const {
    if (m==hash_move) return 1<<30;
    if (!ply && (mask&RailCut) && std::find(cuts.begin(),cuts.end(),m)!=cuts.end())
      return (1<<27)+1+(s.seat_at[m.to]>=0 ? (1<<28) : 0);
    if (s.seat_at[m.to]>=0) return winning_capture(s,m) ?
      (1<<28)+int(cfg.value[s.rank_at[m.to]]*10)*64-int(cfg.value[s.rank_at[m.from]]*10)
      : -(1<<20)+int(cfg.value[s.rank_at[m.to]]*10);
    if (ply<64 && m==killer[ply][0]) return 1<<27;
    if (ply<64 && m==killer[ply][1]) return (1<<27)-1;
    return std::min(history[m.from][m.to],1<<26);
  }
  void generate(const State& s,int ply,Move hint,bool quiet,std::vector<Move>& moves) {
    if (quiet && (mask&TakeOnly)) {
      moves.clear();
      const auto& index=ws->pieces[ply];
      const int count=mask&G1 ? index.count[s.to_move] : kNodes;
      for (int i=0;i<count;++i) {
        const int n=mask&G1 ? index.at[s.to_move][i] : i;
        if (s.seat_at[n]!=s.to_move) continue;
        auto& piece=ws->scratch;
        piece.clear(); gen_piece_moves(StateView{s},s.to_move,n,piece);
        for (auto m:piece) if (winning_capture(s,m)) moves.push_back(m);
      }
    } else if (mask&G1) ws->pieces[ply].generate(s,moves);
    else legal_moves(s,moves);
    if (quiet && !(mask&TakeOnly)) {
      auto skip=[&](Move m){return !winning_capture(s,m);};
      moves.erase(std::remove_if(moves.begin(),moves.end(),skip),moves.end());
    }
    auto key=[&](Move m)->double {
      if (quiet) return cfg.value[s.rank_at[m.to]]*10-cfg.value[s.rank_at[m.from]];
      return priority(s,ply,hint,m);
    };
    if ((mask&G1) || (quiet && (mask&TakeOnly))) ws->order(moves,key);
    else if (quiet) std::stable_sort(moves.begin(),moves.end(),[&](Move a,Move b){return key(a)>key(b);});
    else {
      std::vector<std::pair<int,Move>> ranked; ranked.reserve(moves.size());
      for (auto m:moves) ranked.emplace_back(priority(s,ply,hint,m),m);
      std::stable_sort(ranked.begin(),ranked.end(),[](const auto& a,const auto& b){ return a.first>b.first; });
      for (size_t i=0;i<moves.size();++i) moves[i]=ranked[i].second;
    }
  }
  const std::vector<Move>& choices(const State& s,Move hint,bool quiet,std::vector<Move>& local) {
    const int ply=s.ply-root_ply;
    auto& moves=ws ? ws->lists[ply] : local;
    profile.measure(quiet ? Captures : Ordering,[&]{generate(s,ply,hint,quiet,moves); return 0;});
    if (verify && ws) {
      const int old=mask; mask=G2;
      generate(s,ply,hint,quiet,local);
      mask=old;
      require(local==moves,"acceleration changed move order");
    }
    return moves;
  }
  void child(const State& s,Move m,State& c) {
    if (mask&StepCache) {
      const bool hit=cached_step(s,m,c,rules,generation());
      triggers+=hit;
      if (verify && hit) {
        auto oracle=s; step(oracle,m,rules);
        require(state_hash(oracle)==state_hash(c),"acceleration changed successor");
      }
    } else {
      c=s; profile.measure(Step,[&]{return step(c,m,rules);});
    }
    if (mask&G1) {
      const int i=s.ply-root_ply;
      profile.measure(Index,[&]{
        ws->pieces[i+1]=ws->pieces[i];
        ws->pieces[i+1].update(s,m,c);
        return 0;
      });
    }
    tick();
  }
  double gain(const State& s,Move m) const {
    const auto outcome=resolve(s.rank_at[m.from],s.rank_at[m.to],rules);
    return (outcome==Outcome::DefenderWins ? 0. : cfg.value[s.rank_at[m.to]]) -
           (outcome==Outcome::AttackerWins ? 0. : cfg.value[s.rank_at[m.from]]);
  }
  bool guard(const State& s,Move m) const {
    if (s.seat_at[m.to]>=0 || s.rank_at[m.from]==Bomb || s.rank_at[m.from]==Engineer) return false;
    const auto& road=dist().d;
    for (int e:{int(s.to_move),(s.to_move+2)%kSeats}) {
      const int flag=nearest.root[e];
      if (!s.out[e] && flag>=0 && road[m.to][flag]<=pos(fifth(),"guard_radius") &&
          road[m.to][flag]<road[m.from][flag]) return true;
    }
    return false;
  }
  void rail_cuts(const State& s,const std::vector<Move>& legal) {
    const auto& b=Board::get();
    const auto& road=dist().d;
    std::vector<Move> threats,moves;
    for (int e=0;e<kSeats;++e) if (!s.out[e] && team_of(e)!=team_of(s.to_move)) {
      gen_moves(StateView{s},e,moves);
      for (auto r:moves) {
        if (!b.node(r.from).rail || !b.node(r.to).rail || road[r.from][r.to]<=1) continue;
        for (int ally:{int(s.to_move),(s.to_move+2)%kSeats}) {
          const int flag=nearest.root[ally];
          if (!s.out[ally] && flag>=0 && road[r.to][flag]<=pos(fifth(),"rail_radius")) {
            threats.push_back(r); break;
          }
        }
      }
    }
    if (threats.empty()) return;
    for (auto m:legal) if (b.node(m.to).rail) {
      State after; child(s,m,after);
      if (after.seat_at[m.to]!=s.to_move) continue;
      for (auto r:threats) if (m.to!=r.to) {
        const int e=s.seat_at[r.from];
        if (after.out[e]) continue;
        moves.clear();
        if (after.seat_at[r.from]==e) gen_piece_moves(StateView{after},e,r.from,moves);
        if (std::find(moves.begin(),moves.end(),r)==moves.end()) {
          cuts.push_back(m); ++triggers; break;
        }
      }
    }
  }
  double recapture(const State& s,int target,int depth,int team) {
    if (!depth || s.seat_at[target]<0 || s.result!=Result::Ongoing) return 0;
    std::vector<Move> moves; legal_moves(s,moves);
    const bool us=team_of(s.to_move)==team;
    double best=0; // declining the exchange is always available
    for (auto m:moves) if (m.to==target) {
      State c=s; tick(); step(c,m,rules);
      const double v=(us ? 1 : -1)*gain(s,m)+recapture(c,target,depth-1,team);
      best=us ? std::max(best,v) : std::min(best,v);
    }
    return best;
  }
  double quiesce(const State& s,double alpha,double beta,int qdepth) {
    if (s.result!=Result::Ongoing) return leaf(s,team_of(s.to_move));
    const double stand=leaf(s,team_of(s.to_move));
    if (stand>=beta || qdepth==0) return stand;
    alpha=std::max(alpha,stand);
    std::vector<Move> local;
    for (auto m:choices(s,Move{},true,local)) {
      State c; child(s,m,c);
      if ((mask&G6) && c.result==Result::Ongoing && s.rank_at[m.to]!=Flag &&
          std::equal(std::begin(s.out),std::end(s.out),std::begin(c.out)) &&
          profile.measure(Exchange,[&]{return gain(s,m)+recapture(c,m.to,exchange-1,team_of(s.to_move));})<0) {
        if (!(mask&G9)) ++triggers;
        continue;
      }
      const bool same=team_of(c.to_move)==team_of(s.to_move) || c.result!=Result::Ongoing;
      const double v=c.result!=Result::Ongoing ? leaf(c,team_of(s.to_move))
                    : same ? quiesce(c,alpha,beta,qdepth-1) : -quiesce(c,-beta,-alpha,qdepth-1);
      if (v>=beta) return v;
      alpha=std::max(alpha,v);
    }
    return alpha;
  }
  double negamax(const State& s,int depth,int ply,double alpha,double beta,Move* best,int used=0) {
    if (s.result!=Result::Ongoing) return leaf(s,team_of(s.to_move));
    if (depth==0) return quiesce(s,alpha,beta,cfg.qdepth);
    const uint64_t key=profile.measure(Hash,[&]{ return state_hash(s); })^(uint64_t(used)*0x9e3779b97f4a7c15ULL);
    TTE& e=table()[key&(table().size()-1)];
    Move hash_move{}; hash_move.from=255; hash_move.to=255;
    const double alpha0=alpha;
    if (e.key==key && e.gen==generation()) {
      hash_move.from=e.from; hash_move.to=e.to;
      if (!best && e.depth>=depth) {
        if (e.flag==Exact) return e.v;
        if (e.flag==Lower) alpha=std::max(alpha,double(e.v));
        else beta=std::min(beta,double(e.v));
        if (alpha>=beta) return e.v;
      }
    }
    double bestv=-1e9; Move bm=hash_move;
    int index=0;
    std::vector<Move> local;
    const auto& moves=choices(s,hash_move,false,local);
    const auto narrow=(mask&G9) ? policy().narrow(s,moves,move_dist(),depth) : std::vector<uint8_t>{};
    for (auto m:moves) {
      State c; child(s,m,c);
      double v;
      const bool same=team_of(c.to_move)==team_of(s.to_move);
      int extra=extend(s,c,used);
      if (!ply && (mask&GuardPly) && guard(s,m)) { ++triggers; ++extra; }
      auto search=[&](int d,double a,double b) {
        return same ? negamax(c,d+extra,ply+1,a,b,nullptr,used+extra) :
                     -negamax(c,d+extra,ply+1,-b,-a,nullptr,used+extra);
      };
      const bool reduce=cfg.lmr && !best && depth>=3 && index>=4 && s.seat_at[m.to]<0 &&
                        !(ply<64 && (m==killer[ply][0] || m==killer[ply][1]));
      ++index;
      if (c.result!=Result::Ongoing) v=leaf(c,team_of(s.to_move));
      else if (reduce || (!narrow.empty() && narrow[index-1])) {
        if (mask&G9) ++triggers;
        v=search(depth-2,alpha,alpha+1e-6);
        if (v>alpha) v=search(depth-1,alpha,beta);
      }
      else if ((mask&G5) && index>1) {
        ++triggers;
        v=search(depth-1,alpha,std::nextafter(alpha,beta));
        if (v>alpha && v<beta) v=search(depth-1,alpha,beta);
      } else v=search(depth-1,alpha,beta);
      if (v>bestv) { bestv=v; bm=m; if (best) *best=m; }
      alpha=std::max(alpha,v);
      if (alpha>=beta) {
        if (s.seat_at[m.to]<0 && ply<64 && !(m==killer[ply][0])) { killer[ply][1]=killer[ply][0]; killer[ply][0]=m; }
        if (s.seat_at[m.to]<0) history[m.from][m.to]+=depth*depth;
        break;
      }
    }
    e.key=key; e.gen=generation(); e.v=float(bestv); e.depth=int8_t(depth); e.from=bm.from; e.to=bm.to;
    e.flag=bestv<=alpha0 ? Upper : bestv>=beta ? Lower : Exact;
    return bestv;
  }
  Move choose(const State& s,int max_depth,int& reached,double& value) {
    root_ply=s.ply;
    if (mask&LeafTable) nearest.prepare(s);
    std::vector<Move> local;
    auto& legal=ws ? ws->lists[0] : local;
    if (mask&G1) { ws->pieces[0].reset(s); ws->pieces[0].generate(s,legal); }
    else legal_moves(s,legal);
    Move chosen=legal.front(); reached=0;
    if (mask&RailCut) {
      try { rail_cuts(s,legal); } catch (const OutOfNodes&) { return chosen; }
    }
    for (int d=1;d<=max_depth;++d) {
      Move m=chosen;
      try {
        const bool narrow=(mask&G5) && reached>0;
        const double lo=narrow ? value-aspiration : -1e9, hi=narrow ? value+aspiration : 1e9;
        double v=negamax(s,d,0,lo,hi,&m);
        if (v<=lo || v>=hi) v=negamax(s,d,0,-1e9,1e9,&m);
        value=v;
      } catch (const OutOfNodes&) { break; }
      chosen=m; reached=d;
    }
    return chosen;
  }
};
struct V4 {
  const Rules& rules; uint64_t nodes=0, limit;
  V4(const Rules& r,uint64_t l) : rules(r), limit(l) {}
  void tick() { if (++nodes>limit) throw OutOfNodes{}; }

  static int order(const State& s,Move m) {
    const int t=s.seat_at[m.to];
    if (t<0) return 0;
    return 1000+int(cfg.value[s.rank_at[m.to]]*10)-int(cfg.value[s.rank_at[m.from]]);
  }
  std::vector<Move> moves(const State& s,bool captures_only) const {
    std::vector<Move> all,out; legal_moves(s,all);
    for (auto m:all) {
      const int t=s.seat_at[m.to];
      if (captures_only) {
        if (t<0) continue;
        const auto r=resolve(s.rank_at[m.from],s.rank_at[m.to],rules);
        if (r!=Outcome::AttackerWins && r!=Outcome::BothRemoved) continue;
      }
      out.push_back(m);
    }
    std::stable_sort(out.begin(),out.end(),[&](Move a,Move b){ return order(s,a)>order(s,b); });
    return out;
  }
  using Line=std::vector<Move>;
  static void extend(Line* pv,Move m,const Line& tail) {
    if (!pv) return;
    pv->assign(1,m); pv->insert(pv->end(),tail.begin(),tail.end());
  }
  double quiesce(const State& s,double alpha,double beta,int qdepth,Line* pv=nullptr) {
    if (s.result!=Result::Ongoing) return evaluate(s,team_of(s.to_move),false);
    const double stand=evaluate(s,team_of(s.to_move),false);
    if (stand>=beta || qdepth==0) return stand;
    alpha=std::max(alpha,stand);
    for (auto m:moves(s,true)) {
      Line tail; State c=s; step(c,m,rules); tick();
      const bool same=team_of(c.to_move)==team_of(s.to_move) || c.result!=Result::Ongoing;
      const double v=c.result!=Result::Ongoing ? evaluate(c,team_of(s.to_move),false)
                    : same ? quiesce(c,alpha,beta,qdepth-1,pv ? &tail : nullptr) : -quiesce(c,-beta,-alpha,qdepth-1,pv ? &tail : nullptr);
      if (v>alpha) extend(pv,m,tail);
      if (v>=beta) return v;
      alpha=std::max(alpha,v);
    }
    return alpha;
  }
  double negamax(const State& s,int depth,double alpha,double beta,Move* best,Line* pv=nullptr) {
    if (s.result!=Result::Ongoing) return evaluate(s,team_of(s.to_move),false);
    if (depth==0) return quiesce(s,alpha,beta,cfg.qdepth,pv);
    double bestv=-1e9;
    for (auto m:moves(s,false)) {
      Line tail; State c=s; step(c,m,rules); tick();
      double v;
      if (c.result!=Result::Ongoing) v=evaluate(c,team_of(s.to_move),false);
      else if (team_of(c.to_move)==team_of(s.to_move)) v=negamax(c,depth-1,alpha,beta,nullptr,pv ? &tail : nullptr);
      else v=-negamax(c,depth-1,-beta,-alpha,nullptr,pv ? &tail : nullptr);
      if (v>bestv) { extend(pv,m,tail); bestv=v; if (best) *best=m; }
      alpha=std::max(alpha,v);
      if (alpha>=beta) break;
    }
    return bestv;
  }
  Move choose(const State& s,int max_depth,int& reached,double& value) {
    std::vector<Move> legal; legal_moves(s,legal);
    Move chosen=legal.front(); reached=0;
    for (int d=1;d<=max_depth;++d) {
      Move m=chosen;
      try { value=negamax(s,d,-1e9,1e9,&m); } catch (const OutOfNodes&) { break; }
      chosen=m; reached=d;
    }
    return chosen;
  }
};


} // namespace forge
