#pragma once
#include "survival.h"
#include "../../sim/tactical_search.h"
#include "../v3m/native.h"

namespace forge {
struct Deal {
  std::array<int,kSeats> pick{};
  int first{};
  State start{};
  explicit Deal(int seed) {
    std::istringstream in(read_text("data/derived/layout-lib/layouts.txt"));
    std::string line;
    std::vector<std::array<int8_t,kPiecesPerSeat>> lib;
    std::vector<int> valid;
    while (std::getline(in,line)) {
      std::istringstream row(line); int8_t ranks[kPiecesPerSeat]{};
      for (auto& r:ranks) {
        int x; require(bool(row>>x) && x>=0 && x<RankCount,"bad layout"); r=int8_t(x);
      }
      if (valid_layout(ranks)) valid.push_back(int(lib.size()));
      lib.emplace_back(); std::copy_n(ranks,kPiecesPerSeat,lib.back().begin());
    }
    require(valid.size()>=kSeats && seed>0,"invalid library or seed");
    Rng rng(seed);
    int8_t ranks[kSeats][kPiecesPerSeat];
    for (int seat=0;seat<kSeats;++seat) {
      int i;
      do { i=valid[rng.below(uint32_t(valid.size()))]; }
      while (std::find(pick.begin(),pick.begin()+seat,i)!=pick.begin()+seat);
      pick[seat]=i;
      std::copy(lib[i].begin(),lib[i].end(),ranks[seat]);
    }
    first=cfg.rules.random_first_seat ? int(rng.below(kSeats)) : 0;
    init_state(start,ranks,first,cfg.rules);
  }
};

struct Budget { int nodes; };
struct Decision {
  Move move{};
  int depth=0;
  double value=0;
  uint64_t nodes=0,triggers=0,comparisons=0,proof_nodes=0;
};
struct Player {
  std::string name;
  Decision last{};
  bool verify=false;
  Move choose(const Observation& view,const Rules& rules,Budget budget) {
    const auto s=visible(view);
    require(budget.nodes>0,"bad search budget");
    last={};
    if (name!="v4") {
      const int mask=changes(name) | (name=="G9" ? policy().base : 0);
      if (mask&G3) {
        const uint64_t allowance=uint64_t(budget.nodes)*pos(options(),"proof_share_percent",99)/100;
        const auto claim=tactical::analyze(s,rules,{cfg.proof_depth,allowance});
        last.proof_nodes=claim.nodes;
        if (claim.move && claim.value==team_sign(s.to_move,0)) {
          last.nodes=claim.nodes; last.move=*claim.move; last.depth=claim.depth;
          last.value=cfg.win-cfg.ply_cost*(s.ply+*claim.terminal_distance);
          last.triggers=1;
          return last.move;
        }
      }
      BombReview bomb;
      if (mask&BombCheck) bomb.prepare(s,budget.nodes);
      V5 engine(rules,budget.nodes-last.proof_nodes-bomb.reserve,mask,verify);
      last.move=engine.choose(s,cfg.v5depth,last.depth,last.value);
      if (bomb.reserve) {
        ++engine.triggers;
        last.proof_nodes+=bomb.review(s,last.move,engine.comparisons);
      }
      last.nodes=std::min(engine.limit,engine.nodes)+last.proof_nodes;
      last.triggers=engine.triggers;
      last.comparisons=engine.comparisons;
    } else {
      V4 engine(rules,budget.nodes);
      last.move=engine.choose(s,cfg.v4depth,last.depth,last.value);
      last.nodes=std::min(engine.limit,engine.nodes);
    }
    if (!last.depth) last.value=evaluate(s,team_of(s.to_move),name!="v4");
    return last.move;
  }
};
struct Match {
  Player a,b;
  int team;
  Budget ba,bb;
  v3m::NativeLineup anchor;
  Match(std::string x,std::string y,int t,int na,int nb)
    : a{x},b{y},team(t),ba{na},bb{nb},anchor(x=="v3" || y=="v3",cfg.rules) {
    require(t==0 || t==1,"invalid team");
    require(na>0 && nb>0,"invalid nodes");
  }
  Decision choose(const Observation& view) {
    const bool turn=team_of(view.viewer)==team;
    auto& player=turn ? a : b;
    const auto move=anchor ? anchor.choose(view) : Move{};
    if (player.name=="v3") {
      const auto board=visible(view);
      return {move,0,evaluate(board,team_of(view.viewer),false),0};
    }
    player.choose(view,cfg.rules,turn ? ba : bb);
    return player.last;
  }
};
struct Turn {
  Decision decision;
  StepInfo event;
  int attacker,victim,defender;
};
inline Turn advance(State& s,Decision d) {
  require(is_legal(s,d.move),"illegal trajectory");
  const int attacker=s.rank_at[d.move.from], victim=s.rank_at[d.move.to], defender=s.seat_at[d.move.to];
  return {d,step(s,d.move,cfg.rules),attacker,victim,defender};
}
inline double team_score(Result r,int team) {
  require(r!=Result::Ongoing,"unfinished game");
  if (r==Result::Draw || r==Result::Truncated) return 0.5;
  return (r==Result::Team0Wins)==(team==0) ? 1. : 0.;
}
inline const char* evidence(int attacker,int victim) {
  if (attacker==Bomb && victim==Flag) return "pending_R4";
  if ((attacker==Bomb && victim==Mine) || (attacker==Mine && victim==Bomb)) return "pending_R5";
  return "experimental";
}
inline bool giveaway(const std::vector<Turn>& turns,int index) {
  const auto& now=turns[index];
  if (index==0 || now.event.outcome!=Outcome::AttackerWins || now.victim==Flag) return false;
  const auto& prior=turns[index-1];
  if (prior.event.outcome!=Outcome::Move || prior.event.move.to!=now.event.move.to) return false;
  for (int i=index+1;i<int(turns.size());++i) {
    const auto& reply=turns[i];
    if (reply.event.move.from==now.event.move.to) return true;
    if (team_of(reply.event.seat)==team_of(now.defender))
      return reply.event.move.to!=now.event.move.to || reply.event.outcome==Outcome::DefenderWins;
  }
  return true;
}
inline const char* reason(const Turn& turn,bool gift) {
  if (turn.victim==Flag) return turn.attacker==Bomb ? "bomb_flag" : "flag_taken";
  if (turn.victim==Bomb || (turn.attacker==Bomb && turn.victim>=0)) return "bomb_trade";
  if (turn.event.outcome==Outcome::DefenderWins) return turn.victim==Mine ? "mine" : "failed_attack";
  if (turn.event.outcome==Outcome::AttackerWins) return gift ? "giveaway" : "capture";
  return turn.event.outcome==Outcome::BothRemoved ? "exchange" : "quiet";
}

// Root scores can recover. Search both halves left first, with subtree maxima as certificates.
inline int earliest(const std::vector<double>& maxima,int p,int lo,int hi,double threshold) {
  if (maxima[p]<threshold) return -1;
  if (hi-lo==1) return lo;
  const int mid=(lo+hi)/2;
  int i=earliest(maxima,p*2,lo,mid,threshold);
  return i>=0 ? i : earliest(maxima,p*2+1,mid,hi,threshold);
}
inline void print_slice(const std::vector<Turn>& turns,int end,int team) {
  const int begin=std::max(0,end-cfg.window);
  int n=1;
  while (n<end-begin) n*=2;
  std::vector<double> drops(2*n,-1e9);
  for (int i=begin;i<end;++i) {
    const auto& u=turns[i]; const auto& v=turns[i+1];
    if (team_of(u.event.seat)!=team) continue;
    const double after=(team_of(v.event.seat)==team ? 1 : -1)*v.decision.value;
    drops[n+i-begin]=u.decision.value-after;
  }
  for (int i=n-1;i>0;--i) drops[i]=std::max(drops[2*i],drops[2*i+1]);
  const int index=earliest(drops,1,0,n,cfg.loss);
  std::cout<<",\"slice\":["<<begin<<','<<end<<"],\"loss_team\":"<<team<<",\"first_drop\":";
  if (index<0) std::cout<<"null";
  else std::cout<<"{\"ply\":"<<begin+index<<",\"seat\":"<<int(turns[begin+index].event.seat)
                <<",\"delta\":"<<drops[n+index]<<'}';
}
inline void print_turn(const std::vector<Turn>& turns,int i) {
  const auto& t=turns[i]; const auto& e=t.event;
  std::cout<<"{\"ply\":"<<i<<",\"decision\":{\"seat\":"<<int(e.seat)<<",\"move\":";
  print_move(e.move);
  std::cout<<",\"depth\":"<<t.decision.depth<<",\"root\":"<<t.decision.value
           <<",\"triggers\":"<<t.decision.triggers<<",\"proof_nodes\":"<<t.decision.proof_nodes
           <<",\"nodes\":"<<t.decision.nodes<<",\"attacker\":"<<t.attacker<<",\"target\":"<<t.victim
           <<"},\"hindsight\":{\"tag\":\""<<reason(t,giveaway(turns,i))<<"\",\"evidence\":\""<<evidence(t.attacker,t.victim)
           <<"\",\"outcome\":"<<int(e.outcome)<<",\"eliminated\":"<<int(e.eliminated_mask)
           <<",\"skipped\":"<<int(e.skipped_mask)<<",\"revealed\":"<<int(e.revealed_mask);
  const bool loses=e.outcome==Outcome::DefenderWins || e.outcome==Outcome::BothRemoved;
  const bool taken=e.outcome==Outcome::AttackerWins || e.outcome==Outcome::BothRemoved;
  if (taken && (t.victim==Flag || cfg.value[t.victim]>=cfg.loss))
    print_slice(turns,i,team_of(t.defender));
  else if (loses && cfg.value[t.attacker]>=cfg.loss) print_slice(turns,i,team_of(e.seat));
  std::cout<<"}}";
}
inline void play(int seed,Match& match) {
  const Deal deal(seed);
  State s=deal.start; std::vector<Turn> turns;
  const auto start=Clock::now();
  while (s.result==Result::Ongoing) {
    const auto d=match.choose(full_view(s));
    turns.push_back(advance(s,d)); match.anchor.observe(s.ply,turns.back().event);
  }
  std::cout<<"{\"deal\":"<<seed<<",\"layouts\":"; array_json(std::cout,deal.pick.data(),kSeats);
  std::cout<<",\"first\":"<<deal.first<<",\"a_team\":"<<match.team<<",\"A\":\""<<match.a.name
           <<"\",\"B\":\""<<match.b.name<<"\",\"nodes_a\":"<<match.ba.nodes<<",\"nodes_b\":"<<match.bb.nodes
           <<",\"result\":"<<int(s.result)<<",\"end\":"<<int(turns.back().event.end_reason)
           <<",\"plies\":"<<s.ply<<",\"a_score\":"<<team_score(s.result,match.team)
           <<",\"seconds\":"<<seconds(start)<<",\"turns\":[";
  for (int i=0;i<s.ply;++i) { if (i) std::cout<<','; print_turn(turns,i); }
  std::cout<<"]}\n";
}
} // namespace forge
