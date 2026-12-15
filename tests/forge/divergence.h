#pragma once
#include "arena.h"

namespace forge {
// One shared all-champion game supplies both original continuations. At each
// team's first differing root fork once, then retire the alternative player.
struct Fork {
  int compared=0, ply=-1, seat=-1, end=0;
  uint64_t hash=0;
  Move original{}, replacement{};
  Result result=Result::Ongoing;
};

inline void divergence(int seed,const std::string& name,int nodes) {
  const Deal deal(seed);
  State baseline=deal.start;
  Player champion{"v51pack"}, trial{name};
  std::array<Fork,2> forks{};
  uint64_t work=0;
  const auto start=Clock::now();
  auto choose=[&work](Player& player,const Observation& view,int budget) {
    const auto m=player.choose(view,cfg.rules,{budget});
    work+=player.last.nodes;
    return m;
  };
  while (baseline.result==Result::Ongoing) {
    const auto view=full_view(baseline);
    const Move original=choose(champion,view,cfg.nodes);
    auto& f=forks[team_of(view.viewer)];
    if (f.ply<0) {
      const Move alternative=choose(trial,view,nodes);
      ++f.compared;
      if (!(original==alternative)) {
        f.ply=baseline.ply; f.seat=view.viewer; f.hash=state_hash(visible(view));
        f.original=original; f.replacement=alternative;
        State other=baseline;
        advance(other,Decision{alternative});
        while (other.result==Result::Ongoing)
          advance(other,Decision{choose(champion,full_view(other),cfg.nodes)});
        f.end=other.ply; f.result=other.result;
      }
    }
    advance(baseline,Decision{original});
  }
  std::cout<<"{\"deal\":"<<seed<<",\"layouts\":"; array_json(std::cout,deal.pick.data(),kSeats);
  std::cout<<",\"first\":"<<deal.first<<",\"alternative\":\""<<name<<"\",\"budget\":"<<nodes
           <<",\"champion_nodes\":"<<cfg.nodes<<",\"nodes\":"<<work<<",\"seconds\":"<<seconds(start)
           <<",\"result\":"<<int(baseline.result)<<",\"plies\":"<<baseline.ply<<",\"forks\":[";
  for (int team=0;team<2;++team) {
    const auto& f=forks[team];
    if (team) std::cout<<',';
    const auto result=f.ply<0 ? baseline.result : f.result;
    std::cout<<"{\"team\":"<<team<<",\"compared\":"<<f.compared<<",\"ply\":"<<f.ply;
    if (f.ply>=0) {
      std::cout<<",\"seat\":"<<f.seat<<",\"position\":\""<<f.hash<<"\",\"old\":";
      print_move(f.original); std::cout<<",\"new\":"; print_move(f.replacement);
    }
    std::cout<<",\"result\":"<<int(result)<<",\"plies\":"<<(f.ply<0 ? baseline.ply : f.end)
             <<",\"before\":"<<team_score(baseline.result,team)<<",\"after\":"<<team_score(result,team)<<'}';
  }
  std::cout<<"]}\n";
}
} // namespace forge
