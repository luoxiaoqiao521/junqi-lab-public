#pragma once
#include "../../sim/v5_search.h"
#include "../full_information_fixtures.h"
#include <type_traits>
#include <cmath>

namespace ev {
using namespace jq;
static_assert(!std::is_invocable_v<decltype(v5::choose),const State&,const Rules&,const v5::Config&,bool>);
static_assert(std::is_invocable_v<decltype(v5::choose),const Observation&,const Rules&,const v5::Config&,bool>);

inline void v5_controls(const Rules& rules,v5::Config config) {
  const auto view=[](const State& s) { return observe(s,s.to_move,IdentityVisibility::AllIdentities); };
  const auto win=c5::known_win();
  const Move flag{uint8_t(c5::point(1,4,1)),uint8_t(c5::point(1,5,1))};
  expect_value(v5::choose(view(win),rules,config).move==flag && v5::choose(view(win),rules,config,true).move==flag,
               "V5 missed an immediate flag win");

  auto trade=c5::two_flags();
  const Move exchange{uint8_t(c5::point(0,4,0)),uint8_t(c5::point(0,4,1))};
  c5::put(trade,0,1,exchange.from,Engineer);
  c5::put(trade,1,1,exchange.to,Mine);
  c5::put(trade,1,2,c5::point(1,4,3),Platoon);
  auto one_layer=config; one_layer.max_depth=1;
  expect_value(is_legal(trade,exchange) && v5::choose(view(trade),rules,one_layer).move==exchange,
               "V5 missed the profitable mine exchange");

  auto suicide=c5::two_flags();
  c5::put(suicide,0,1,exchange.from,Platoon);
  c5::put(suicide,1,1,exchange.to,Marshal);
  expect_value(is_legal(suicide,exchange) && !(v5::choose(view(suicide),rules,config).move==exchange),
               "V5 chose a losing collision");

  auto rail=c5::empty_position();
  const int source=c5::point(0,0,0), target=c5::point(0,0,4);
  c5::put(rail,0,0,c5::point(0,5,1),Flag);
  c5::put(rail,0,1,source,Regiment);
  c5::put(rail,1,0,target,Flag);  // Synthetic rail flag exercises the one-move term.
  c5::put(rail,1,1,c5::point(1,1,0),Platoon);
  const auto& roads=Board::get().road(source);
  expect_value(std::find(roads.begin(),roads.end(),target)==roads.end() &&
               is_legal(rail,{uint8_t(source),uint8_t(target)}),"V5 railway fixture must require a railway move");
  auto no_threat=config; no_threat.threat=0;
  expect_value(std::abs(v5::detail::evaluate(rail,0,config,false)-v5::detail::evaluate(rail,0,no_threat,false)-config.threat)<1e-9,
               "V5 missed railway flag pressure");
  c5::put(rail,0,2,c5::point(0,0,2),Mine);
  expect_value(v5::detail::evaluate(rail,0,config,false)==v5::detail::evaluate(rail,0,no_threat,false),
               "V5 railway flag pressure ignored the blocker");

  const auto opening=v5::deal(config.library,1,rules);
  State root; init_state(root,opening.ranks,opening.first,rules);
  const int max_depth=config.max_depth;
  config.max_depth=1;
  const auto first=v5::choose(view(root),rules,config);
  expect_value(first.depth==1 && first.nodes>0 && first.nodes<config.nodes,"V5 fixture requires a completed first layer");
  config.max_depth=max_depth; config.nodes=first.nodes;
  const auto tight=v5::choose(view(root),rules,config);
  expect_value(tight.move==first.move && tight.value==first.value && tight.depth==1 && tight.nodes==config.nodes,
               "V5 discarded the completed layer at its budget");
  std::cout<<"PASS V5 exchange, suicide, flag, rail pressure, node limit and observation signature\n";
}
}  // namespace ev
