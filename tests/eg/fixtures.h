#pragma once
#include "../full_information_fixtures.h"
#include "measurement.h"
#include <chrono>

namespace eg_test {
using namespace jq;

inline State three_ply_win() {
  auto root=c5::empty_position();
  c5::put(root,0,0,c5::point(0,5,1),Flag);
  c5::put(root,3,0,c5::point(3,5,1),Flag);
  c5::put(root,0,1,c5::point(0,3,1),Regiment);
  c5::put(root,3,1,c5::point(3,1,1),Company);
  c5::put(root,2,0,c5::point(2,5,1),Flag);
  c5::put(root,2,1,c5::point(3,4,1),Engineer);
  c5::put(root,2,2,c5::point(2,5,3),Mine);
  return root;
}

inline void proof_controls(const Rules& rules, const endgame_play::Limits& limits) {
  const auto root=three_ply_win();
  tactical::detail::Search cache(rules,{3,limits.tactical_nodes});
  const auto start=std::chrono::steady_clock::now();
  const auto cold=cache.run(root);
  const auto warmed=std::chrono::steady_clock::now();
  const auto warm=cache.run(root);
  const auto searched=std::chrono::steady_clock::now();
  const auto negative=tactical::analyze(root,rules,{2,limits.tactical_nodes});
  expect_value(cold.value==1 && cold.terminal_distance==3 && cold.move && cold.proof_nodes>0,
               "EG positive three-ply prover control failed");
  expect_value(!negative.budget_exhausted && negative.depth==2 && negative.value==0,
               "EG shallow prover claimed the three-ply win");
  expect_value(!warm.budget_exhausted && cold.move==warm.move && cold.value==warm.value &&
               cold.terminal_distance==warm.terminal_distance && warm.table_hits>cold.table_hits,
               "EG tactical proof differed with a warm transposition table");
  std::cout<<"PASS tactical depth=3/2 nodes_limit="<<limits.tactical_nodes
           <<" measured_nodes="<<cold.nodes<<'/'<<warm.nodes-cold.nodes<<'/'<<negative.nodes
           <<" cold_us="<<std::chrono::duration_cast<std::chrono::microseconds>(warmed-start).count()
           <<" warm_us="<<std::chrono::duration_cast<std::chrono::microseconds>(searched-warmed).count()<<'\n';
}

inline void oracle_controls(const Rules& rules,const endgame_play::Limits& limits) {
  const auto root=c5::known_win();
  const auto control_rules=c5::oracle_rules(rules,3);
  review_endgame::EndgameSolver oracle(control_rules,{true,false,limits.oracle_nodes});
  const auto start=std::chrono::steady_clock::now();
  const auto cold=oracle.solve(root);
  const auto warmed=std::chrono::steady_clock::now();
  const auto warm=oracle.solve(root);
  const auto end=std::chrono::steady_clock::now();
  c5::equivalent(cold,warm);
  expect_value(cold.value==1 && cold.optimal.front()==warm.optimal.front() && oracle.hits()>0,
               "EG oracle cache control did not revisit the same proven win");
  std::cout<<"PASS oracle nodes_limit="<<limits.oracle_nodes<<" hits="<<oracle.hits()
           <<" cold_us="<<std::chrono::duration_cast<std::chrono::microseconds>(warmed-start).count()
           <<" warm_us="<<std::chrono::duration_cast<std::chrono::microseconds>(end-warmed).count()<<'\n';
}
}
