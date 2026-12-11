#include "../../sim/intruder_guard.h"
#include "../full_information_fixtures.h"
#include <chrono>
#include <iostream>

using namespace jq;
using c5::point;

Observation position(int area,int row,Rank hitter,Rank target,bool blocked=false) {
  auto state=c5::empty_position();
  const int from=point(area,blocked ? 5 : 4,blocked ? 1 : 0);
  c5::put(state,0,0,from,hitter);
  const int to=point(area,row,row==4 ? 1 : 0);
  c5::put(state,1,0,to,target);
  expect_value(is_legal(state,{uint8_t(from),uint8_t(to)})!=blocked,"IB control reachability differs");
  return observe(state,0,IdentityVisibility::AllIdentities);
}

int main() {
  const Move home{uint8_t(point(0,4,0)),uint8_t(point(0,4,1))};
  const Move ally{uint8_t(point(2,4,0)),uint8_t(point(2,4,1))};
  const auto good=position(0,4,Bomb,Division);
  const auto foreign=position(1,4,Bomb,Marshal);
  const auto partner=position(2,4,Bomb,Marshal);
  const auto low=position(0,4,Bomb,Brigade);
  const auto forward=position(0,3,Bomb,Marshal);
  const auto hq=position(0,4,Bomb,Marshal,true);
  const auto nonbomb=position(0,4,Marshal,Division);
  const auto check=[](const Observation& view,std::optional<Move> expected) {
    expect_value(intruder_guard::pick(view)==expected,"IB guard fixture differs");
    if (!expected) return;
    const auto state=visible_terminal_board(view);
    expect_value(state && is_legal(*state,*expected),"IB guard proposed an illegal move");
  };
  check(good,home);
  check(position(0,5,Bomb,Marshal),Move{home.from,uint8_t(point(0,5,0))});
  check(partner,ally);
  for (const auto& view:{foreign,low,forward,hq,nonbomb}) check(view,{});
  auto both=good;
  for (const int n:{ally.from,ally.to}) {
    both.seats[n]=partner.seats[n];
    both.ranks[n]=partner.ranks[n];
  }
  check(both,ally);
  both.ranks[ally.to]=Division;
  check(both,home.from<ally.from ? home : ally);
  const Move old{home.from,uint8_t(point(0,3,0))};
  expect_value(intruder_guard::select(good,false,old,{})==old &&
               intruder_guard::select(good,true,old,{})==home &&
               intruder_guard::select(good,true,home,old)==old,"IB override precedence differs");
  expect_value(!intruder_guard::enabled(parse_json("{}")) &&
               !intruder_guard::enabled(parse_json("{\"intruder_bomb\":false}")) &&
               intruder_guard::enabled(parse_json("{\"intruder_bomb\":true}")),"IB config fixture differs");
  const std::array observations{good,partner,foreign,low,forward,hq,nonbomb,both};
  constexpr int iterations=200000;
  int selected=0;
  const auto start=std::chrono::steady_clock::now();
  for (int n=0;n<iterations;++n)
    selected+=intruder_guard::pick(observations[n%observations.size()]).has_value();
  const auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
  expect_value(selected==75000,"IB cost probe result differs");
  std::cout<<"PASS IB controls attempts="<<iterations<<" selected="<<selected
           <<" ns_per_root="<<ns/iterations<<" search_nodes=0\n";
}
