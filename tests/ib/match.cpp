#include "../../sim/decision.h"
#include "../../sim/intruder_guard.h"
#include "../../sim/review_geometry.h"
#include "../v3m/native.h"
#include "../../core/layout.h"
#include <chrono>
#include <iostream>
#include <utility>

namespace {
using namespace jq;
using Clock=std::chrono::steady_clock;
constexpr auto full=IdentityVisibility::AllIdentities;
const auto heuristic=simulation_policy("heuristic-3-all");

struct Opening {
  int8_t ranks[kSeats][kPiecesPerSeat]{};
  uint64_t layout=0;
  int first;

  Opening(uint64_t seed,const Rules& rules) {
    Rng rng(seed);
    for (auto& seat:ranks) {
      generate_layout(seat,rng);
      for (const auto rank:seat) layout=mix_seed(layout,rank+1);
    }
    first=rules.random_first_seat ? int(rng.below(kSeats)) : 0;
  }

  State rotate(int rotation,const Rules& rules) const {
    int8_t rotated[kSeats][kPiecesPerSeat]{};
    for (int seat=0;seat<kSeats;++seat)
      std::copy_n(ranks[seat],kPiecesPerSeat,rotated[(seat+rotation)%kSeats]);
    State state;
    init_state(state,rotated,(first+rotation)%kSeats,rules);
    return state;
  }
};

struct Game {
  State state;
  v3m::NativeLineup players;
  EndReason reason=EndReason::None;
  int eligible=0, changed=0;

  Game(State root,const Rules& rules) : state(root), players(true,rules) {}
  Observation view() const { return observe(state,state.to_move,full); }

  StepInfo play(Move move,const Rules& rules) {
    expect_value(is_legal(state,move),"IB illegal move");
    const auto event=step(state,move,rules);
    players.observe(state.ply,event);
    reason=event.end_reason;
    return event;
  }

  void finish(const Rules& rules,int team=-1) {
    while (state.result==Result::Ongoing) {
      const auto observation=view();
      const auto old=players.choose(observation);
      if (team_of(state.to_move)==team) {
        const auto next=intruder_guard::pick(observation);
        eligible+=next.has_value();
        changed+=next && !(*next==old);
        play(next.value_or(old),rules);
      } else play(old,rules);
    }
  }
};

void end_json(const State& state,EndReason reason) {
  std::cout<<'['<<int(state.result)<<','<<state.ply<<','<<int(reason)<<']';
}

void move_json(Move move) { std::cout<<'['<<int(move.from)<<','<<int(move.to)<<']'; }

void heuristic_leg(State state,Move root,const Rules& rules,uint64_t key) {
  std::array<Rng,kSeats> streams{Rng(mix_seed(key,1)),Rng(mix_seed(key,2)),
                                Rng(mix_seed(key,3)),Rng(mix_seed(key,4))};
  auto event=step(state,root,rules);
  while (state.result==Result::Ongoing) {
    const auto view=observe(state,state.to_move,full);
    Move move;
    expect_value(game_scorer(view,rules,heuristic,nullptr,nullptr,full)
                 .choose(streams[state.to_move],move),"IB heuristic move failed");
    event=step(state,move,rules);
  }
  end_json(state,event.end_reason);
}

struct Arrival {
  int target=-1, owner=-1, ply=-1;

  int reply(const Observation& view) {
    if (target<0) return -1;
    if (view.ply<=ply+2 && view.team(view.turn)!=view.team(Board::get().node(target).seat)) return -1;
    const int node=std::exchange(target,-1);
    return view.seat_at(node)==owner && view.team(view.turn)==view.team(Board::get().node(node).seat) ? node : -1;
  }

  void observe(const StepInfo& event,const Observation& view) {
    if (target>=0) return;
    const int node=event.move.to;
    const auto& square=Board::get().node(node);
    if (square.seat>=0 && view.team(square.seat)!=view.team(event.seat) && square.r>=4 &&
        view.seat_at(node)==event.seat && view.rank_at(node)>=Division)
      *this={node,event.seat,view.ply};
  }
};

std::optional<Move> probe_bomb(const Observation& view,int target) {
  if (target<0) return {};
  std::vector<Move> legal;
  gen_moves(view,view.turn,legal);
  std::optional<Move> bomb;
  for (const auto move:legal)
    if (move.to==target && view.rank_at(move.from)==Bomb) bomb=move;
  return bomb;
}

int64_t ns_since(Clock::time_point start) {
  return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();
}

void effect(const Game& game,Move old,Move next,const Rules& rules,uint64_t seed,int repeats) {
  const auto native_start=Clock::now();
  Game alternative=game;
  alternative.play(next,rules);
  alternative.finish(rules);
  const auto native_ns=ns_since(native_start);
  std::cout<<",\"native\":";
  end_json(alternative.state,alternative.reason);
  std::cout<<",\"heuristic\":[";
  const auto heuristic_start=Clock::now();
  for (int k=0;k<repeats;++k) {
    if (k) std::cout<<',';
    const auto key=mix_seed(seed,mix_seed(game.state.ply,k));
    std::cout<<'[';
    heuristic_leg(game.state,old,rules,key);
    std::cout<<',';
    heuristic_leg(game.state,next,rules,key);
    std::cout<<']';
  }
  std::cout<<"],\"native_ns\":"<<native_ns<<",\"heuristic_ns\":"<<ns_since(heuristic_start);
}

int distance_to_flag(const Observation& view,int target) {
  const int area=Board::get().node(target).seat;
  for (int node=0;node<kNodes;++node) {
    if (view.seat_at(node)!=area || view.rank_at(node)!=Flag) continue;
    return review_geometry::route_to_flag(view,node,view.rank_at(target),{target});
  }
  return -1;
}

void candidate(const Game& game,const Observation& view,Move old,Move next,int first_target,
               bool guard,bool p18,const Rules& rules,uint64_t seed,int repeats,bool distances) {
  std::cout<<"{\"ply\":"<<view.ply<<",\"actor\":"<<view.turn<<",\"rank\":"<<view.rank_at(next.to)
           <<",\"area\":"<<int(Board::get().node(next.to).seat)<<",\"old_rank\":"<<view.rank_at(old.from)
           <<",\"old_target_rank\":"<<view.rank_at(old.to)<<",\"first_response\":"<<(next.to==first_target)
           <<",\"guard\":"<<guard<<",\"p18\":"<<p18<<",\"old\":";
  move_json(old);
  std::cout<<",\"next\":";
  move_json(next);
  if (distances) std::cout<<",\"flag_distance\":"<<distance_to_flag(view,next.to);
  if (!(old==next)) effect(game,old,next,rules,seed,repeats);
  std::cout<<'}';
}

void roots(const Opening& opening,const Rules& rules,uint64_t seed,int repeats,bool distances) {
  Game game(opening.rotate(0,rules),rules);
  Arrival arrival;
  bool comma=false;
  int64_t guard_ns=0;
  std::cout<<",\"roots\":[";
  while (game.state.result==Result::Ongoing) {
    const auto view=game.view();
    const auto old=game.players.choose(view);
    const int first_target=arrival.reply(view);
    const auto start=Clock::now();
    const auto guard=intruder_guard::pick(view);
    guard_ns+=ns_since(start);
    const auto p18=probe_bomb(view,first_target);
    if (guard) {
      if (std::exchange(comma,true)) std::cout<<',';
      candidate(game,view,old,*guard,first_target,true,guard==p18,rules,seed,repeats,distances);
    }
    if (p18 && !(p18==guard)) {
      if (std::exchange(comma,true)) std::cout<<',';
      candidate(game,view,old,*p18,first_target,false,true,rules,seed,repeats,distances);
    }
    const auto event=game.play(old,rules);
    arrival.observe(event,game.view());
  }
  std::cout<<"],\"guard_ns\":"<<guard_ns<<",\"end\":";
  end_json(game.state,game.reason);
}

void whole(const Opening& opening,const Rules& rules) {
  std::cout<<",\"rotations\":[";
  for (int rotation=0;rotation<kSeats;++rotation) {
    if (rotation) std::cout<<',';
    const auto state=opening.rotate(rotation,rules);
    Game off(state,rules), on(state,rules);
    off.finish(rules);
    on.finish(rules,0);
    std::cout<<"{\"rotation\":"<<rotation<<",\"first\":"<<int(state.to_move)<<",\"off\":";
    end_json(off.state,off.reason);
    std::cout<<",\"on\":";
    end_json(on.state,on.reason);
    std::cout<<",\"eligible\":"<<on.eligible<<",\"changed\":"<<on.changed<<'}';
  }
  std::cout<<']';
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==5,"usage: ib RULES {roots|roots-distance|whole} SEED REPEATS");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error) && !rules.ccw && !rules.marshal_reveals_flag,
                 "IB pilot requires clockwise, no-reveal rules");
    const auto seed=std::stoull(argv[3]);
    const Opening opening(seed,rules);
    std::cout<<"{\"layout\":\""<<opening.layout<<"\",\"first\":"<<opening.first;
    const std::string_view mode=argv[2];
    if (mode=="roots" || mode=="roots-distance") roots(opening,rules,seed,std::stoi(argv[4]),mode=="roots-distance");
    else if (mode=="whole") whole(opening,rules);
    else throw std::invalid_argument("invalid IB stage");
    std::cout<<"}\n";
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
