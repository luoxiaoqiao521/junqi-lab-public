#pragma once
#include "flag_loss.h"
#include "stats.h"

namespace forge {
inline const Json& puzzle_spec() {
  static const auto spec=parse_json(read_text("tests/fgr0/study.json"));
  return spec;
}

inline void fifth_test(std::istream& in,bool confirm) {
  const Test test(cfg.j.at(confirm ? "C" : "S"));
  const int stride=confirm ? pos(puzzle_spec(),"per_cycle") : 1;
  const int cap=confirm ? stride*pos(puzzle_spec(),"cycles") : pos(options(),"cap");
  const int minimum=pos(fifth(),"futility_pairs");
  const double floor=score(fifth().at("futility_elo").integer());
  int bin=0,n=0,points=0,decision=0;
  double llr=0;
  Counts bins{};
  bool futile=false;
  while (n<cap && !decision && !futile && in>>bin) {
    require(bin>=0 && bin<=4,"invalid fifth score");
    ++bins[bin]; ++n; points+=bin;
    if (n%stride) continue;
    llr=test.llr(bins);
    decision=test.verdict(llr);
    futile=!confirm && !decision && n>=minimum && double(points)/(4*n)<floor;
  }
  require(n>0 && n%stride==0,"incomplete confirmation cycle");
  std::cout<<"{\"pairs\":"<<n<<",\"llr\":"<<llr<<",\"decision\":"<<decision
           <<",\"futile\":"<<(futile ? "true" : "false")<<",\"bins\":";
  array_json(std::cout,bins.data(),5); std::cout<<"}\n";
}

// The answer is never sent to the executable. Only the referee sees the future
// capture square and deadline. Validate the visible root before making any decision.
inline void puzzle_trial(std::istream& in,int count,char** names) {
  int seed,ply,end,target;
  uint64_t hash;
  const int budget=pos(puzzle_spec(),"judge_nodes");
  while (in>>seed>>ply) {
    const auto s=prefix(seed,ply,in);
    const auto view=full_view(s);
    require(bool(in>>end>>target>>hash) && target>=0 && target<kNodes && s.rank_at[target]==Flag &&
            team_of(s.seat_at[target])==team_of(s.to_move) && end>ply && state_hash(visible(view))==hash,
            "misaligned defence puzzle");
    std::cout<<"{\"seed\":"<<seed<<",\"ply\":"<<ply<<",\"hash\":\""<<hash<<"\",\"trials\":[";
    for (int i=0;i<count;++i) {
      Player player{names[i]};
      const auto start=Clock::now();
      const Move m=player.choose(view,cfg.rules,{cfg.nodes});
      const auto elapsed=seconds(start);
      require(is_legal(s,m),"illegal puzzle move");
      Defence tree{s.seat_at[target],target,end+2,budget,nullptr,true};
      int pass=0;
      try { pass=tree.saves(s,m) ? 1 : -1; } catch (const OutOfNodes&) { /* unknown */ }
      if (i) std::cout<<',';
      std::cout<<"{\"name\":\""<<names[i]<<"\",\"pass\":"<<pass<<",\"nodes\":"<<player.last.nodes
               <<",\"judge_nodes\":"<<budget-tree.left<<",\"triggers\":"<<player.last.triggers
               <<",\"replacements\":"<<player.last.comparisons<<",\"seconds\":"<<elapsed<<",\"move\":";
      print_move(m); std::cout<<'}';
    }
    std::cout<<"]}\n";
  }
  require(in.eof(),"bad puzzle prefix");
}
} // namespace forge
