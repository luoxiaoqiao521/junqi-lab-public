#pragma once
#include "defence.h"

namespace forge {
// Remove one flag only from the champion's pressure, advance and legal-hit terms.
// This changes neither the board nor the referee. Both searches see identical legal moves.
inline void mask_flag(Nearest& lookup,int owner) {
  lookup.root[owner]=-1;
  const int side=1-team_of(owner), bit=1<<(owner/2);
  for (int mask=0;mask<4;++mask) if (mask&bit)
    for (int eng=0;eng<2;++eng)
      std::copy_n(lookup.distance[side][mask^bit][eng],kNodes,lookup.distance[side][mask][eng]);
}

struct Curve {
  double base=0;
  std::vector<double> values;
  Move choice{};
  uint64_t nodes=0;
};
inline Curve curve(const State& s,int mask,int budget,double clock=0) {
  const auto start=Clock::now();
  V5 engine(cfg.rules,budget,changes("v51pack"));
  Curve result;
  int reached=0;
  engine.choose(s,0,reached,result.base);
  if (mask>=0) mask_flag(engine.nearest,mask);
  result.base=engine.leaf(s,team_of(s.to_move));
  for (int d=1;d<=cfg.v5depth;++d) {
    Move m;
    try {
      const auto v=engine.negamax(s,d,0,-1e9,1e9,&m);
      if (clock>0 && seconds(start)>clock) break;
      result.values.push_back(v);
      result.choice=m;
      result.nodes=engine.nodes;
    } catch (const OutOfNodes&) { break; }
  }
  return result;
}

inline void warning(const Case& x) {
  const double threshold=param("danger_centipoints")/100.;
  int stat=-1,search=-1,missing=0,n=0;
  double pressure=0,change=0;
  for (int i=0;i<x.end && (stat<0 || search<0);++i) if (x.defence(i)) {
    const auto& s=x.states[i];
    Nearest lookup;
    lookup.prepare(s);
    mask_flag(lookup,x.owner);
    const double delta=evaluate(s,x.team,true,true,&lookup)-evaluate(s,x.team,true,true);
    if (stat<0 && delta>=threshold) { stat=i; pressure=delta; }
    if (search>=0) continue;
    const auto full=curve(s,-1,cfg.nodes),masked=curve(s,x.owner,cfg.nodes);
    ++n;
    const size_t depth=std::min(full.values.size(),masked.values.size());
    if (!depth) { ++missing; continue; }
    const double diff=masked.values[depth-1]-full.values[depth-1];
    if (diff>=threshold) { search=i; change=diff; }
  }
  std::cout<<",\"static\":"<<(stat<0 ? -1 : x.end-stat)<<",\"search\":"<<(search<0 ? -1 : x.end-search)
           <<",\"static_delta\":"<<pressure<<",\"search_delta\":"<<change
           <<",\"search_roots\":"<<n<<",\"missing\":"<<missing;
}

// Describe only observed changes on the boundary. Never infer a causal move from an unresolved prefix.
inline const char* change_at(const Case& x,int i) {
  const auto& s=x.states[i];
  const auto m=x.moves[i];
  const auto& c=x.states[i+1];
  const auto& d=dist().d;
  if (x.defence(i) && s.rank_at[m.from]==Bomb && d[m.to][x.target]>2) return "bomb_elsewhere";
  if (x.defence(i) && s.to_move!=x.owner && d[m.to][x.target]>d[m.from][x.target]) return "partner_away";
  if ((!x.defence(i) && s.seat_at[m.to]>=0 && d[m.to][x.target]<=2 && c.seat_at[m.to]!=s.seat_at[m.to]) ||
      (x.defence(i) && d[m.from][x.target]<=2 && c.seat_at[m.to]!=s.to_move)) return "guard_lost";
  for (int seat=0;seat<kSeats;++seat) if (team_of(seat)!=x.team && !c.out[seat]) {
    std::vector<Move> a,b;
    gen_moves(StateView{s},seat,a);
    gen_moves(StateView{c},seat,b);
    for (auto r:b) if (d[r.from][r.to]>1 && d[r.to][x.target]<=2 &&
                        std::find(a.begin(),a.end(),r)==a.end()) return "rail_open";
  }
  if (!x.defence(i) && d[m.to][x.target]<d[m.from][x.target]) return "attacker_advanced";
  if (x.defence(i) && d[m.to][x.target]>d[m.from][x.target]) return "moved_away";
  return "other_tempo";
}

inline void horizon(const Case& x) {
  const auto start=Clock::now();
  const int begin=std::max(0,x.end-param("judge_plies"));
  int spent=0,bound=x.end;
  std::vector<int> values;
  for (int i=begin;i<x.end;++i) {
    // A restricted attacker winning against ALL defences is a valid negative certificate.
    int v=judge(x,i,x.end+1,spent,nullptr,&x.moves);
    if (v!=-1) v=judge(x,i,x.end+1,spent);
    values.push_back(v);
  }
  while (bound>begin && values[bound-begin-1]==-1) --bound;
  const bool exact=bound>begin && values[bound-begin-1]==1;
  const int move=std::max(0,bound-1);
  x.id(move);
  std::cout<<",\"boundary\":"<<bound<<",\"exact\":"<<exact<<",\"start\":"<<begin
           <<",\"board\":\""<<change_at(x,move)<<"\",\"before\":[";
  for (size_t i=0;i<values.size();++i) { if (i) std::cout<<','; std::cout<<values[i]; }
  std::cout<<"],\"judge_nodes\":"<<spent<<",\"judge_seconds\":"<<seconds(start);
  warning(x);
}

// Exploratory after the absolute test saturated at the opening. Do not replace its output.
struct Rise {
  std::vector<std::pair<int,double>> history;
  int first=-1;
  void push(int ply,double pressure) {
    for (auto [i,v]:history)
      if (first<0 && ply-i<=pos(fourth(),"defence_plies") &&
          pressure-v>=param("danger_centipoints")/100.) first=ply;
    history.emplace_back(ply,pressure);
  }
};
inline void rise(const Case& x) {
  Rise stat,search;
  int roots=0,missing=0;
  for (int i=0;i<x.end && (stat.first<0 || search.first<0);++i) if (x.defence(i)) {
    const auto& s=x.states[i];
    const auto full=curve(s,-1,cfg.nodes),masked=curve(s,x.owner,cfg.nodes);
    ++roots;
    stat.push(i,masked.base-full.base);
    const size_t d=std::min(full.values.size(),masked.values.size());
    if (!d) ++missing;
    else search.push(i,masked.values[d-1]-full.values[d-1]);
  }
  std::cout<<"\"static\":"<<(stat.first<0 ? -1 : x.end-stat.first)
           <<",\"search\":"<<(search.first<0 ? -1 : x.end-search.first)
           <<",\"roots\":"<<roots<<",\"missing\":"<<missing;
}

// Extend the already proved suffix in the 30 sampled cases. A recorded attacking move
// to a lost child is a certificate. Defensive choices must all fail to extend the suffix.
inline void refine(const Case& x,int bound) {
  const int start=std::max(0,x.end-param("judge_plies")-cfg.multiplier);
  require(bound>=x.begin-(param("judge_plies")-pos(fourth(),"defence_plies")) && bound<=x.end,"bad bound");
  int spent=0,v=-1;
  while (bound>start) {
    const int i=bound-1;
    if (x.defence(i)) {
      v=judge(x,i,x.end+1,spent,nullptr,&x.moves,nullptr,cfg.multiplier);
      if (v!=-1) v=judge(x,i,x.end+1,spent,nullptr,nullptr,nullptr,cfg.multiplier);
      if (v!=-1) break;
    }
    --bound;
  }
  const int i=std::max(0,bound-1);
  x.id(i);
  std::cout<<",\"boundary\":"<<bound<<",\"exact\":"<<(v==1)<<",\"start\":"<<start
           <<",\"board\":\""<<change_at(x,i)<<"\",\"nodes\":"<<spent;
}

// Timed depth counts iterations that actually completed inside the clock. Discard the overrun.
inline void battery(const Case& x,int i) {
  const auto& s=x.states.at(i);
  const auto view=full_view(s);
  Player player{"v51pack"};
  auto start=Clock::now();
  const auto m=player.choose(view,cfg.rules,{cfg.nodes});
  const double elapsed=seconds(start);
  const auto timed=curve(s,-1,param("deep_nodes"),param("clock_ms")/1000.);
  const auto deep=curve(s,-1,param("deep_nodes"));
  const auto control=curve(s,-1,cfg.nodes);
  require(int(control.values.size())==player.last.depth && (!player.last.depth ||
          (m==control.choice && control.values.back()==player.last.value)),"V5 instrumentation drift");
  require(!deep.values.empty(),"no deep search");
  x.id(i);
  std::cout<<",\"seconds\":"<<elapsed<<",\"nodes\":"<<player.last.nodes<<",\"depth\":"<<player.last.depth
           <<",\"clock_depth\":"<<timed.values.size()<<",\"clock_nodes\":"<<timed.nodes
           <<",\"static\":"<<deep.base<<",\"deep\":"<<deep.values.back()<<",\"deep_depth\":"<<deep.values.size()
           <<",\"same\":"<<(deep.choice==m);
}
} // namespace forge
