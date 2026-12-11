#include "../../core/layout.h"
#include "../../core/expect.h"
#include "../../observe/filter.h"
#include "../../sim/log.h"
#include "../../sim/private_player.h"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <iostream>

namespace {
using namespace jq;
using Clock = std::chrono::steady_clock;

struct Game {
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  int first;
  std::vector<std::tuple<int,int,Outcome>> collisions;
  std::vector<PrivatePublicEvent> events;
  Result final_result;
};

PrivatePublicEvent public_event(const State& state,const StepInfo& step) {
  return {state.ply,step.seat,step.move,step.outcome,step.revealed_mask,step.eliminated_mask,step.skipped_mask};
}

bool same_event(const PrivatePublicEvent& a,const PrivatePublicEvent& b) {
  return a.ply==b.ply && a.actor==b.actor && a.move==b.move && a.collision==b.collision &&
      a.revealed==b.revealed && a.retired==b.retired && a.skipped==b.skipped;
}

Game reference(uint64_t seed,const Rules& rules,std::vector<double>& milliseconds) {
  Game game{};
  Rng rng(seed);
  for (auto& layout:game.layouts) generate_layout(layout,rng);
  game.first=rules.random_first_seat ? int(rng.below(kSeats)) : 0;
  State state;
  init_state(state,game.layouts,game.first,rules);
  PrivatePlayers players(true,rules,true);
  while (state.result==Result::Ongoing) {
    Move selected;
    const auto view=observe(state,state.to_move);
    const auto start=Clock::now();
    players.choose(view,selected);
    milliseconds.push_back(std::chrono::duration<double,std::milli>(Clock::now()-start).count());
    expect_value(is_legal(state,selected),"v3n reference chose an illegal move");
    const int attacker=state.id_at[selected.from],defender=state.id_at[selected.to];
    const auto event=step(state,selected,rules);
    if (defender>=0) game.collisions.emplace_back(attacker,defender,event.outcome);
    game.events.push_back(public_event(state,event));
    players.observe(game.events.back());
  }
  game.final_result=state.result;
  return game;
}

void swap_hidden(Game& copy,int focal,const Rules& rules) {
  const auto rank=[&](int id) { return copy.layouts[id/kPiecesPerSeat][id%kPiecesPerSeat]; };
  const auto compatible=[&](const auto& collision) {
    const auto [attacker,defender,outcome]=collision;
    return resolve(rank(attacker),rank(defender),rules)==outcome;
  };
  for (int seat=0;seat<kSeats;++seat) {
    if (seat==focal) continue;
    auto& layout=copy.layouts[seat];
    const auto regular=[&](int i) { return layout[i]>=Bomb && layout[i]<Marshal && layout[i]!=Engineer; };
    for (int a=0;a<kPiecesPerSeat;++a) {
      if (!regular(a)) continue;
      for (int b=a+1;b<kPiecesPerSeat;++b) {
        if (!regular(b) || layout[a]==layout[b]) continue;
        // These hidden ranks follow the same motion rules and never trigger a flag reveal.
        std::swap(layout[a],layout[b]);
        if (valid_layout(layout) && std::all_of(copy.collisions.begin(),copy.collisions.end(),compatible)) return;
        std::swap(layout[a],layout[b]);
      }
    }
  }
  throw std::runtime_error("v3n isolation fixture contains no interchangeable hidden pair");
}

int compare_hidden(const Game& game,int focal,const Rules& rules) {
  auto swapped=game;
  swap_hidden(swapped,focal,rules);
  State left,right;
  init_state(left,game.layouts,game.first,rules);
  init_state(right,swapped.layouts,swapped.first,rules);
  expect_value(state_hash(left)!=state_hash(right),"v3n hidden truth did not change");
  const PrivateSessionInit init{focal,rules,{0,next_seat(0,rules),2,next_seat(2,rules)},1000};
  auto a=make_private_session(init),b=make_private_session(init);
  std::vector<PrivatePublicEvent> pending;
  int decisions=0;
  for (const auto& event:game.events) {
    expect_value(left.to_move==event.actor && right.to_move==event.actor,"v3n paired actor diverged");
    if (event.actor==focal) {
      const auto u=observe(left,focal),v=observe(right,focal);
      expect_value(same_observation(u,v),"v3n hidden swap altered the focal observation");
      const auto m=a->choose(u,pending),n=b->choose(v,pending);
      expect_value(m==n && m==event.move,"v3n fixed-history decisions diverged");
      ++decisions;
      pending.clear();
    }
    expect_value(is_legal(left,event.move) && is_legal(right,event.move),"v3n paired move is illegal");
    const auto step_left=step(left,event.move,rules),step_right=step(right,event.move,rules);
    expect_value(same_event(event,public_event(left,step_left)) && same_event(event,public_event(right,step_right)),
                 "v3n public event sequence diverged after the hidden swap");
    pending.push_back(event);
  }
  expect_value(decisions>0 && left.result==game.final_result && right.result==game.final_result,
               "v3n incomplete isolation replay");
  return decisions;
}

void run(const char* path,uint64_t first_seed) {
  Rules rules;
  std::string error;
  expect_value(parse_rules(read_text(path),rules,error) && !rules.ccw && has_private_player(),
               "v3n isolation requires the private build and clockwise rules");
  double native_seconds=0.0;
  int decisions=0;
  std::vector<double> milliseconds;
  for (int i=0;i<16;++i) {
    const auto start=Clock::now();
    auto game=reference(first_seed+uint64_t(i),rules,milliseconds);
    native_seconds+=std::chrono::duration<double>(Clock::now()-start).count();
    decisions+=compare_hidden(game,i%kSeats,rules);
  }
  std::sort(milliseconds.begin(),milliseconds.end());
  const auto percentile=[&](double q) { return milliseconds[size_t(std::ceil(q*double(milliseconds.size())))-1]; };
  std::cout<<"{\"games\":16,\"isolation_passed\":16,\"focal_decisions\":"<<decisions
           <<",\"benchmark_decisions\":"<<milliseconds.size()<<",\"p50_ms\":"<<percentile(0.50)
           <<",\"p95_ms\":"<<percentile(0.95)<<",\"max_ms\":"<<milliseconds.back()
           <<",\"games_per_second\":"<<16.0/native_seconds<<"}\n";
}
}

int main(int argc,char** argv) {
  try {
    if (argc!=3) throw std::invalid_argument("usage: v3n_isolation RULES FIRST_SEED");
    run(argv[1],std::stoull(argv[2]));
  } catch (const std::exception& error) { std::cerr<<error.what()<<'\n'; return 1; }
}
