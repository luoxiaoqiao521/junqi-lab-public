#pragma once
#include "arena.h"
#include "../../sim/tactical_search.h"

namespace forge {
inline Move read_move(std::istream& in) {
  int from,to;
  require(bool(in>>from>>to) && from>=0 && from<kNodes && to>=0 && to<kNodes,"bad move encoding");
  return {uint8_t(from),uint8_t(to)};
}
inline double branch(V4& search,State s,Move move,int depth,V4::Line* line) {
  const int team=team_of(s.to_move);
  step(s,move,cfg.rules);
  if (s.result!=Result::Ongoing) return evaluate(s,team,false);
  const double v=search.negamax(s,depth-1,-1e9,1e9,nullptr,line);
  return team_of(s.to_move)==team ? v : -v;
}
struct Finding {
  int depth=0;
  double loss=-1,previous=-1;
  Move best{},prior{};
  V4::Line pv;
  bool strict() const { return previous>=cfg.loss && loss>=cfg.loss; }
};
inline Finding assess(const Observation& view,Move played) {
  const State s=visible(view);
  require(is_legal(s,played),"unknown played move");
  std::vector<Move> legal;
  legal_moves(s,legal);
  Finding f;
  if (legal.size()<2) return f;
  V4 judge(cfg.rules,cfg.judge);
  for (int d=1;d<=cfg.v4depth;++d) {
    Move m;
    try { judge.negamax(s,d,-1e9,1e9,&m); } catch (const OutOfNodes&) { break; }
    f.prior=f.best; f.best=m; f.depth=d;
  }
  if (!f.depth) return f;
  try {
    V4 exact(cfg.rules,uint64_t(cfg.judge)*cfg.multiplier);
    const double best=branch(exact,s,f.best,f.depth,nullptr);
    const double actual=f.best==played ? best : branch(exact,s,played,f.depth,&f.pv);
    f.loss=std::max(0.,best-actual);
    if (f.depth<2 || f.loss<cfg.loss) return f;
    V4 prior(cfg.rules,uint64_t(cfg.judge)*cfg.multiplier);
    const double prev=branch(prior,s,f.prior,f.depth-1,nullptr);
    f.previous=std::max(0.,prev-branch(prior,s,played,f.depth-1,nullptr));
  } catch (const OutOfNodes&) { /* an incomplete comparison stays unknown */ }
  return f;
}
inline void print_pv(State s,const Finding& f,Move played) {
  const auto team=team_of(s.to_move);
  int worst=Unknown;
  const char* status="experimental";
  std::cout<<",\"pv\":[";
  for (int i=-1;i<int(f.pv.size());++i) {
    const Move m=i<0 ? played : f.pv[i];
    if (i>=0) std::cout<<',';
    print_move(m);
    const auto t=advance(s,Decision{m});
    const auto lost=[&](int rank) {
      if (worst!=Flag && (rank==Flag || worst==Unknown || cfg.value[rank]>cfg.value[worst])) {
        worst=rank; status=evidence(t.attacker,t.victim);
      }
    };
    if (team_of(t.event.seat)==team &&
        (t.event.outcome==Outcome::DefenderWins || t.event.outcome==Outcome::BothRemoved)) lost(t.attacker);
    if (t.defender>=0 && team_of(t.defender)==team &&
        (t.event.outcome==Outcome::AttackerWins || t.event.outcome==Outcome::BothRemoved)) lost(t.victim);
  }
  std::cout<<"],\"lost_rank\":"<<worst<<",\"pv_evidence\":\""<<status<<'"';
}
inline void print_finding(const State& s,Move played) {
  const auto view=full_view(s);
  const auto f=assess(view,played);
  std::cout<<"{\"ply\":"<<s.ply<<",\"team\":"<<team_of(s.to_move)<<",\"seat\":"<<int(s.to_move)<<",\"depth\":"<<f.depth
           <<",\"loss\":"<<f.loss<<",\"previous\":"<<f.previous<<",\"strict\":"<<(f.strict()?"true":"false")
           <<",\"played\":"; print_move(played);
  if (f.depth>0) { std::cout<<",\"best\":"; print_move(f.best); }
  if (f.depth>1) { std::cout<<",\"prior_best\":"; print_move(f.prior); }
  if (f.strict()) {
    std::cout<<",\"position\":\""<<state_hash(visible(view))<<'"';
    print_pv(visible(view),f,played);
  }
  std::cout<<"}\n";
}
inline void diagnose(int seed,int team,std::istream& in) {
  const Deal deal(seed);
  State s=deal.start;
  int n; require(bool(in>>n) && n>0,"empty game");
  for (int i=0;i<n;++i) {
    const auto m=read_move(in);
    if (team<0 || team_of(s.to_move)==team) print_finding(s,m);
    advance(s,Decision{m});
  }
  require(s.result!=Result::Ongoing,"missing end");
  std::cout<<"{\"result\":"<<int(s.result)<<",\"plies\":"<<s.ply<<",\"first\":"<<deal.first<<",\"layouts\":";
  array_json(std::cout,deal.pick.data(),kSeats); std::cout<<"}\n";
}
inline State prefix(int seed,int ply,std::istream& in,Match* match=nullptr) {
  State s=Deal(seed).start;
  require(ply>=0,"negative ply");
  while (s.ply<ply) {
    const auto m=read_move(in);
    if (match && match->anchor) match->anchor.choose(full_view(s));
    const auto t=advance(s,Decision{m});
    if (match) match->anchor.observe(s.ply,t.event);
  }
  require(s.result==Result::Ongoing,"terminal root");
  return s;
}
inline void rebuild_bank(std::istream& in) {
  int seed,ply;
  while (in>>seed>>ply) {
    const auto s=prefix(seed,ply,in);
    print_finding(s,read_move(in));
  }
}
inline void benchmark(const std::string& name,int nodes,int mode,std::istream& in) {
  int seed,ply;
  Player engine{name}; engine.verify=mode==2;
  while (in>>seed>>ply) {
    profile={}; profile.active=mode==3;
    Match history(name,"v5rt",0,nodes,nodes);
    auto s=prefix(seed,ply,in,name=="v3" ? &history : nullptr);
    auto view=full_view(s);
    auto start=Clock::now();
    const auto m=name=="v3" ? history.anchor.choose(view) : engine.choose(view,cfg.rules,{nodes});
    const double elapsed=seconds(start);
    require(is_legal(s,m),"illegal benchmark move");
    std::cout<<"{\"deal\":"<<seed<<",\"ply\":"<<ply<<",\"nodes\":"<<engine.last.nodes
             <<",\"seconds\":"<<elapsed<<",\"depth\":"<<engine.last.depth<<",\"move\":";
    print_move(m);
    std::cout<<",\"root\":"<<engine.last.value<<",\"triggers\":"<<engine.last.triggers
             <<",\"comparisons\":"<<engine.last.comparisons<<",\"search_proof\":"<<engine.last.proof_nodes;
    if (mode==3) profile.print();
    if (mode==1) {
      const auto board=visible(view); start=Clock::now();
      const auto claim=tactical::analyze(board,cfg.rules,{cfg.proof_depth,uint64_t(cfg.proof)});
      const double t=seconds(start);
      std::cout<<",\"proof_seconds\":"<<t<<",\"proof_nodes\":"<<claim.nodes<<",\"proof_value\":"<<claim.value;
    }
    std::cout<<"}\n";
  }
}
inline void rollout(int seed,int team,const std::string& opponent,int ply,std::istream& in) {
  Match match("v5rt",opponent,team,cfg.nodes,cfg.nodes);
  State s=prefix(seed,ply,in,&match);
  require(team_of(s.to_move)==team,"not champion root");
  if (match.anchor) match.anchor.choose(full_view(s));
  auto m=read_move(in);
  while (true) {
    const auto turn=advance(s,Decision{m});
    match.anchor.observe(s.ply,turn.event);
    if (s.result!=Result::Ongoing) break;
    m=match.choose(full_view(s)).move;
  }
  std::cout<<"{\"score\":"<<team_score(s.result,team)<<",\"plies\":"<<s.ply<<",\"result\":"<<int(s.result)<<"}\n";
}
} // namespace forge
