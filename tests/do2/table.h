#pragma once
#include "../do1/model.h"
#include "../../sim/private_player.h"
#include <chrono>
#include <iostream>

namespace do2 {
using namespace jq;
using Clock=std::chrono::steady_clock;
constexpr auto dark=IdentityVisibility::OwnAndPublic;
inline Json plan() { return parse_json(read_text("tests/do2/plan.json")); }

struct Config : do1::Settings {
  explicit Config(const Json& j) : Settings(parse_json(read_text(j.at("settings").str().c_str()))) {
    const auto base=parse_json(read_text(j.at("settings").str().c_str()));
    const auto text=match_observation_config(read_text(base.at("observation_file").str().c_str()),rules,dark);
    expect_value(j.at("schema").str()=="DO2-B-1" && validate_observation(text,rules)==dark &&
                 nodes==j.at("nodes").integer() && nodes==65536 && proof.nodes==250000 &&
                 j.at("max_ms").integer()==2000,"four-dark profile");
    obs_hash=fnv1a(text.data(),text.size());
    isolation_seed=j.at("isolation_seed").integer();
  }
};

struct Timing {
  int n=0;
  double ms=0,peak=0;
  void add(Clock::time_point start) {
    const double t=std::chrono::duration<double,std::milli>(Clock::now()-start).count();
    ++n; ms+=t; peak=std::max(peak,t);
  }
  void print() const {
    std::cout<<"{\"n\":"<<n<<",\"ms\":"<<ms<<",\"max_ms\":"<<peak<<"}";
  }
};

struct Table {
  const Config& cfg;
  State state;
  PublicReplyHistory proof;
  PrivatePlayers players;
  Timing gate;
  int calls=0,wins=0;

  static State opening(const v5::Deal& deal,const Rules& rules) {
    State s;
    init_state(s,deal.ranks,deal.first,rules);
    return s;
  }
  Table(const v5::Deal& deal,const Config& c) : cfg(c),state(opening(deal,c.rules)),
      proof(state,true,true),players(true,c.rules,true) { proof.refine_live_opening(); }
  Move practice() {
    const auto v=observe(state,state.to_move,dark);
    const auto start=Clock::now();
    Move m;
    expect_value(players.choose(v,m),"practice engine missing");
    const auto result=dark_proof::pick(v,proof,cfg.rules,cfg.proof);
    gate.add(start);
    calls+=result.attempted;
    wins+=result.move.has_value();
    return result.move.value_or(m);
  }
  StepInfo play(Move m) {
    expect_value(is_legal(state,m),"illegal move");
    const State before=state;
    const auto e=step(state,m,cfg.rules);
    players.observe({state.ply,e.seat,m,e.outcome,e.revealed_mask,e.eliminated_mask,e.skipped_mask});
    proof.advance_live(before,state,e,cfg.rules);
    return e;
  }
};
}
