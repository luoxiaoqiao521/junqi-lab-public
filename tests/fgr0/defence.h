#pragma once
#include "study.h"

namespace forge {
inline bool rail_block(const State& before,const State& after,int target,Move m) {
  const auto& b=Board::get();
  if (!b.node(m.to).rail || after.seat_at[m.to]!=before.to_move) return false;
  for (int seat=0;seat<kSeats;++seat) if (team_of(seat)!=team_of(before.to_move) && !after.out[seat]) {
    std::vector<Move> a,z;
    gen_moves(StateView{before},seat,a);
    gen_moves(StateView{after},seat,z);
    for (auto r:a) if (r.to!=m.to && b.node(r.from).rail && b.node(r.to).rail &&
                       dist().d[r.from][r.to]>1 && dist().d[r.to][target]<=2 &&
                       std::find(z.begin(),z.end(),r)==z.end()) return true;
  }
  return false;
}

inline void motif(const Case& x,int i,Move m) {
  const auto& s=x.states[i];
  auto child=s;
  const auto e=step(child,m,cfg.rules);
  const bool takes=e.outcome==Outcome::AttackerWins || e.outcome==Outcome::BothRemoved;
  const bool recapture=takes && i && x.moves[i-1].to==m.to && x.states[i-1].seat_at[m.to]>=0;
  const bool bomb=s.rank_at[m.from]==Bomb, engineer=s.rank_at[m.from]==Engineer;
  const bool rail=rail_block(s,child,x.target,m),mine=s.rank_at[m.to]==Mine;
  const auto& d=dist().d;
  const bool guard=child.seat_at[m.to]==s.to_move && d[m.to][x.target]<d[m.from][x.target];
  const char* name=rail ? "rail" : recapture ? "recapture" : bomb ? "bomb" : engineer ? "engineer" :
                   takes ? "capture" : guard ? "guard" : "other";
  std::cout<<",\"motif\":\""<<name<<"\",\"bomb\":"<<bomb<<",\"engineer\":"<<engineer
           <<",\"rail\":"<<rail<<",\"mine\":"<<mine<<",\"guard\":"<<guard<<",\"takes\":"<<takes
           <<",\"recapture\":"<<recapture<<",\"partner\":"<<(s.to_move!=x.owner)
           <<",\"revealed\":"<<s.flag_revealed[x.owner];
}

// Full windows on both branches, at the same depth. Carry no transposition table across comparisons.
inline double forced_score(const State& s,Move m,int depth,int limit=param("comparison_nodes")) {
  V5 engine(cfg.rules,limit,changes("v51pack"));
  int reached=0; double value=0;
  engine.choose(s,0,reached,value);
  State child;
  engine.child(s,m,child);
  const int side=team_of(s.to_move);
  if (child.result!=Result::Ongoing) return engine.leaf(child,side);
  return team_sign(child.to_move,side)*engine.negamax(child,depth-1,1,-1e9,1e9,nullptr);
}

inline void probe(const Case& x,int i,Move answer) {
  const auto& s=x.states.at(i);
  require(x.defence(i) && is_legal(s,answer),"invalid comparison position");
  x.id(i);
  Player champion{"v51pack"};
  const auto chosen=champion.choose(full_view(s),cfg.rules,{cfg.nodes});
  if (x.status=="line") {
    const int d=champion.last.depth;
    std::cout<<",\"depth\":"<<d;
    for (const int limit:{param("comparison_nodes")*cfg.multiplier,param("judge_nodes")*cfg.multiplier}) {
      try {
        const auto gap=forced_score(s,chosen,d,limit)-forced_score(s,answer,d,limit);
        std::cout<<",\"gap\":"<<gap<<",\"limit\":"<<limit;
        return;
      } catch (const OutOfNodes&) { /* retry once at the case-study cap */ }
    }
    std::cout<<",\"gap\":null,\"limit\":"<<param("judge_nodes")*cfg.multiplier;
    return;
  }
  const auto deep=champion.choose(full_view(s),cfg.rules,{param("deep_nodes")});
  int spent=0;
  const int result=judge(x,i,x.end+2,spent,nullptr,nullptr,&deep);
  std::cout<<",\"pass\":"<<result<<",\"changed\":"<<(!(deep==chosen))<<",\"depth\":"<<champion.last.depth;
}

inline void compare(const State& s,Move answer,Decision chosen) {
  int seen=0,last=0;
  std::cout<<",\"gaps\":[";
  for (int d=1;d<=std::max(param("comparison_depth"),chosen.depth);++d) {
    try {
      const double diff=answer==chosen.move ? 0 :
        forced_score(s,chosen.move,d)-forced_score(s,answer,d);
      if (last++) std::cout<<',';
      std::cout<<diff;
      if (!seen && diff<=1e-5) seen=d;
    } catch (const OutOfNodes&) { break; }
  }
  std::cout<<"],\"seen\":"<<seen<<",\"depth\":"<<chosen.depth;
}

// Latest root with a witness. A restricted attacking plan can refute a full defence,
// but only a full proof admits a tactic. Unknown later roots remain censored.
inline int last_root(const Case& x,Move& answer,int& spent,int& censored) {
  const bool line=x.status=="line";
  for (int i=x.end-1;i>=x.first;--i) if (x.defence(i)) {
    if (i==x.first) {
      answer=x.prior;
      require(judge(x,i,x.end+1,spent,nullptr,line ? &x.moves : nullptr,&answer)==1,"lost archive witness");
      return i;
    }
    const int restricted=judge(x,i,x.end+1,spent,&answer,&x.moves);
    if (restricted<0) continue;
    const int result=line ? restricted : judge(x,i,x.end+1,spent,&answer);
    if (result>0) return i;
    if (result==0) ++censored;
  }
  throw std::runtime_error("no defence");
}

inline void delay(const Case& x,int i,Move& answer,int& spent) {
  auto plan=x.moves;
  const int cap=param("delay_cap");
  plan.resize(plan.size()+cap); // Sentinel (0,0) selects the archive's ordered legal fallback.
  int gain=1,verdict=1;
  while (gain<cap) {
    Move best;
    verdict=judge(x,i,x.end+1+gain,spent,&best,&plan);
    if (verdict!=1) break;
    ++gain;
    answer=best;
  }
  const int unrestricted=judge(x,i,x.end+1,spent,nullptr,nullptr,&answer);
  std::cout<<",\"gain\":"<<gain<<",\"bound\":"<<verdict<<",\"free\":"<<unrestricted;
}

inline void extract(const Case& x) {
  require(x.first>=0,"missing witness");
  int spent=0,censored=0;
  Move answer;
  const int i=last_root(x,answer,spent,censored);
  x.id(i);
  const auto& s=x.states[i];
  if (x.status=="line") delay(x,i,answer,spent);
  else {
    const int deeper=judge(x,i,x.end+2,spent,nullptr,nullptr,&answer);
    std::cout<<",\"deeper\":"<<deeper;
  }
  require(is_legal(s,answer),"invalid defence");
  Player champion{"v51pack"};
  const auto move=champion.choose(full_view(s),cfg.rules,{cfg.nodes});
  const int success=judge(x,i,x.end+1,spent,nullptr,nullptr,&move);
  std::cout<<",\"pass\":"<<success<<",\"same\":"<<(move==answer)<<",\"recorded\":"<<(move==x.moves[i])
           <<",\"later_unknown\":"<<censored<<",\"spent\":"<<spent<<",\"answer\":";
  print_move(answer);
  motif(x,i,answer);
  compare(s,answer,champion.last);
}
} // namespace forge
