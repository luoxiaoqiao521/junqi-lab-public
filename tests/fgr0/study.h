#pragma once
#include "../forge/flag_loss.h"
#include "../forge/stats.h"

namespace forge {
inline Json spec;
inline int param(const char* name) { return pos(spec,name); }
inline void settings() {
  cfg.load("config/forge.json");
  spec=parse_json(read_text("tests/fgr0/study.json"));
  require(param("schema")==1 && cfg.nodes==20000 && cfg.rules.eliminate_exhausted_movers &&
          cfg.rules.flag_eliminates && !cfg.lmr && param("judge_nodes")>cfg.multiplier*pos(fourth(),"defence_nodes") &&
          param("judge_plies")>pos(fourth(),"defence_plies") && param("comparison_depth")<=cfg.v5depth &&
          param("deep_nodes")>cfg.nodes && param("extensions")<=4 && param("race_depth")<=4,
          "invalid FGR0 settings");
}

struct Case {
  int deal,team,end,first,roots,owner,target,begin;
  std::string status;
  Move prior;
  History states;
  std::vector<Move> moves;
  bool defence(int i) const { return team_of(states[i].to_move)==team; }
  uint64_t hash(int i) const { return state_hash(states.at(i)); }
  void read(std::istream& in) {
    require(bool(in>>team>>end>>first>>roots>>status),"missing event");
    prior=read_move(in);
    auto s=Deal(deal).start;
    for (int i=0;i<=end;++i) {
      states.push_back(visible(full_view(s)));
      moves.push_back(read_move(in));
      advance(s,Decision{moves.back()});
    }
    target=moves.back().to;
    owner=states.back().seat_at[target];
    require(states.back().rank_at[target]==Flag && team_of(owner)==team && s.out[owner],"wrong capture");
    begin=std::max(0,end-pos(fourth(),"defence_plies"));
    int count=0;
    for (int i=begin;i<end;++i) count+=defence(i);
    require(count==roots && (first<0 || (defence(first) && is_legal(states[first],prior) &&
            !(moves[first]==prior))),"misaligned defence");
  }
  void id(int i) const {
    std::cout<<"\"ply\":"<<i<<",\"hash\":\""<<hash(i)<<'"';
  }
};

inline void census(std::istream& in) {
  int seed,n,team;
  while (in>>seed>>n>>team) {
    auto s=Deal(seed).start;
    std::cout<<"{\"captures\":[";
    int k=0;
    for (int i=0;i<n;++i) {
      const auto m=read_move(in);
      if (s.rank_at[m.to]==Flag && team_of(s.seat_at[m.to])==team) {
        if (k++) std::cout<<',';
        std::cout<<"["<<s.ply<<",\""<<state_hash(visible(full_view(s)))<<"\"]";
      }
      advance(s,Decision{m});
    }
    require(team_score(s.result,team)==0,"wrong losing team");
    std::cout<<"],\"result\":"<<int(s.result)<<",\"plies\":"<<s.ply<<"}\n";
  }
  require(in.eof(),"bad census");
}

// Binary minimax through the original capture, including skipped turns and exhaustion.
// Unknown is distinct from a refutation. The final-ply shortcut is the forge's v2 lemma.
inline int judge(const Case& x,int i,int deadline,int& spent,Move* best=nullptr,
                 const std::vector<Move>* plan=nullptr,const Move* force=nullptr,int multiplier=1) {
  const int limit=param("judge_nodes")*multiplier;
  Defence tree{x.owner,x.target,deadline,limit,plan,true};
  const auto& s=x.states.at(i);
  const bool us=x.defence(i);
  int value=us ? -1 : 1;
  try {
    for (auto m:tree.ordered(s)) {
      if (force && !(m==*force)) continue;
      if (tree.saves(s,m)==us) {
        if (best) *best=m;
        value=-value;
        break;
      }
    }
  } catch (const OutOfNodes&) { value=0; }
  spent+=limit-tree.left;
  return value;
}

inline void pilot(const Case& x) {
  const auto start=Clock::now();
  int spent=0,n=0;
  for (int i=std::max(0,x.end-param("judge_plies"));i<x.begin;++i) {
    judge(x,i,x.end+1,spent);
    ++n;
  }
  std::cout<<"\"positions\":"<<n<<",\"nodes\":"<<spent<<",\"seconds\":"<<seconds(start);
}
} // namespace forge
