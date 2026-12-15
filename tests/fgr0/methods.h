#pragma once
#include "study.h"
#include <queue>

namespace forge {
// BFS on frozen blockers, through empty destinations only until final contact.
// The moving piece's starting square becomes vacant. Every edge uses core movement.
struct Route {
  int length=99;
  Move first{};
  int entry=-1;
};
struct Walker {
  const State& s;
  int from,at;
  int seat_at(int n) const { return n==at ? s.seat_at[from] : n==from ? kNone : s.seat_at[n]; }
  int rank_at(int n) const { return n==at ? s.rank_at[from] : s.rank_at[n]; }
  int team(int seat) const { return team_of(seat); }
};
inline Route route(const State& s,int team,int target,int limit) {
  Route best;
  if (target<0) return best;
  struct Way { int at,d; Move first; };
  for (int from=0;from<kNodes;++from) {
    const int seat=s.seat_at[from];
    if (seat<0 || team_of(seat)!=team || !can_leave_node(s.rank_at[from],from)) continue;
    if (from==target) return {0,{},from};
    std::bitset<kNodes> seen;
    seen.set(from);
    std::queue<Way> work;
    work.push({from,0,{}});
    while (!work.empty()) {
      const auto node=work.front();
      work.pop();
      if (node.d>=limit || node.d+1>=best.length) continue;
      const Walker view{s,from,node.at};
      visit_piece_targets(view,seat,node.at,[&](int to) {
        if (seen[to]) return false;
        seen.set(to);
        const Move first=node.d ? node.first : Move{uint8_t(from),uint8_t(to)};
        if (to==target) {
          if (s.seat_at[to]<0 || resolve(s.rank_at[from],s.rank_at[to],cfg.rules)!=Outcome::DefenderWins)
            best={node.d+1,first,node.at};
          return true;
        }
        if (view.seat_at(to)<0 && node.d+1<limit) work.push({to,node.d+1,first});
        return false;
      });
    }
  }
  return best;
}

struct Race {
  Route attack[2],block[2];
  Race(const State& s,int owner,int target) {
    const auto f=flags(s);
    const int us=team_of(owner),limit=param("race_depth");
    attack[1-us]=route(s,1-us,target,limit);
    for (int seat=0;seat<kSeats;++seat) if (team_of(seat)!=us && f[seat]>=0) {
      const auto path=route(s,us,f[seat],limit);
      if (path.length<attack[us].length) attack[us]=path;
    }
    for (int side:{0,1}) block[side]=route(s,side,attack[1-side].entry,limit);
  }
  int priority(Move m,int side) const {
    const auto& hit=attack[side];
    const auto& stop=block[side];
    const bool urgent=attack[1-side].length<=hit.length;
    if (m==stop.first) return urgent ? 3 : 1;
    return m==hit.first ? 2 : 0;
  }
};

// Specialise the forge alpha-beta for a binary flag objective. Reuse V5 generation,
// move ordering and child accounting. No TT reuse, reductions or evaluation cutoffs.
// -1/0/+1 mean refuted/unresolved/proved. A nonterminal shallow leaf never certifies safety.
struct FlagAB : V5 {
  const Case& x;
  int method,cap,attempts=0,extended=0,races=0;
  explicit FlagAB(const Case& item,int mode)
    : V5(cfg.rules,param("method_nodes"),0),x(item),method(mode),cap(param("extensions")) {}
  bool changed(const State& s,const State& c) const {
    if (c.result!=Result::Ongoing) return false;
    const auto a=reverse_hits(s,flags(s)),b=reverse_hits(c,flags(c));
    const int us=team_of(s.to_move);
    for (int e=0;e<kSeats;++e)
      if ((team_of(e)==us && b[e]>a[e]) || (team_of(e)!=us && b[e]<a[e])) return true;
    return false;
  }
  void reorder(const State& s,std::vector<Move>& moves) {
    if (method!=2 || s.ply-root_ply>1) return;
    ++races;
    const Race race(s,x.owner,x.target);
    const auto score=[&](Move m){return race.priority(m,team_of(s.to_move));};
    std::stable_sort(moves.begin(),moves.end(),[&](Move a,Move b){return score(a)>score(b);});
  }
  int search(const State& s,int depth,int left,int alpha,int beta) {
    if (s.out[x.owner]) return -1;
    if (s.ply>x.end || s.result!=Result::Ongoing) return 1;
    const bool us=team_of(s.to_move)==x.team;
    Defence lemma{x.owner,x.target,x.end+1,0};
    if (!us && lemma.hit(s)) return -1;
    if (!us && s.ply==x.end && lemma.multiple_movers(s)) return 1;
    if (depth<=0) return 0;
    std::vector<Move> moves;
    generate(s,s.ply-root_ply,Move{},false,moves);
    reorder(s,moves);
    int value=us ? -1 : 1;
    for (auto m:moves) {
      State c;
      child(s,m,c);
      const int extra=left && changed(s,c) ? 1 : 0;
      extended+=extra;
      const auto v=search(c,depth-1+extra,left-extra,alpha,beta);
      value=us ? std::max(value,v) : std::min(value,v);
      if (us) alpha=std::max(alpha,value);
      else beta=std::min(beta,value);
      if (alpha>=beta) break;
    }
    return value;
  }
  int window() {
    int value=-1;
    try {
      for (int i=x.end-1;i>=x.begin;--i) if (x.defence(i)) {
        root_ply=i;
        ++attempts;
        const int d=x.end+1-i;
        int v=0;
        if (method==1 && d>cap) v=search(x.states[i],d-cap,cap,-1,1);
        if (!v) v=search(x.states[i],d,0,-1,1);
        value=std::max(value,v);
        if (value>0) break;
      }
    } catch (const OutOfNodes&) { return 0; }
    return value;
  }
};

inline void methods(const Case& x,int mask) {
  x.id(x.begin);
  for (int i=0;i<3;++i) if (mask&(1<<i)) {
    const auto start=Clock::now();
    FlagAB solver(x,i);
    const int result=solver.window();
    const char* arm=i==0 ? "plain" : i==1 ? "extend" : "race";
    std::cout<<",\""<<arm<<"\":{\"v\":"<<result<<",\"nodes\":"<<std::min(solver.nodes,solver.limit)
             <<",\"roots\":"<<solver.attempts<<",\"extensions\":"<<solver.extended
             <<",\"races\":"<<solver.races<<",\"seconds\":"<<seconds(start)<<'}';
  }
}
} // namespace forge
