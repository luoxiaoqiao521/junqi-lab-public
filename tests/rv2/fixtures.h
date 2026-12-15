#pragma once
#include "routes.h"
#include "../bottom_and_rail_cases.h"

namespace rv2 {
using namespace jq;

inline Rules profile(const std::string& name,bool v2) {
  Rules rules;
  std::string error;
  const auto text=read_text("config/"+name+(v2?"-v2.json":".json"));
  expect_value(parse_rules(text,rules,error),"profile rejected");
  expect_value(!rules.ccw && rules.marshal_reveals_flag==v2 &&
               rules.no_progress_limit==(v2?71:70) && !rules.reset_on_capture_only,"profile values");
  const auto obs=read_text(v2?"config/observation-reveal.json":"config/observation.json");
  expect_value(validate_observation(obs,rules)==IdentityVisibility::OwnAndPublic,"four-dark required");
  for (const auto key:{"marshal_death.reveal_flag","draw.no_progress.limit"}) {
    auto incomplete=parse_json(text);
    incomplete.object.at("experimental").object.erase(key);
    Rules invalid;
    expect_value(!parse_rules(dump_json(incomplete),invalid,error),"missing experimental key accepted");
  }
  return rules;
}

inline State four_seats() {
  State state=movement_fixture(0);
  for (int seat=0;seat<kSeats;++seat) {
    state.out[seat]=false;
    const int base=seat*kPiecesPerSeat;
    if (seat>=2) place_single_case_piece(state,base,movement_point(seat,5,1),Flag);
    place_single_case_piece(state,base+1,movement_point(seat,2,1),Company);
  }
  return state;
}

inline void quiet_test(const Rules& rules,int limit) {
  auto state=four_seats();
  for (int ply=1;ply<=limit;++ply) {
    const int seat=state.to_move;
    const auto from=state.node_of[seat*kPiecesPerSeat+1];
    const auto to=movement_point(seat,2,Board::get().node(from).c==1?2:1);
    const Move move{from,to};
    expect_value(is_legal(state,move),"quiet test requires legal move");
    const auto info=step(state,move,rules);
    expect_value(state.no_progress==ply && state.ply==ply && info.outcome==Outcome::Move,"quiet clock");
    expect_value(state.result==(ply==limit?Result::Draw:Result::Ongoing) &&
                 info.end_reason==(ply==limit?EndReason::NoProgressDraw:EndReason::None),"draw boundary");
  }
}

inline void contact_test(const Rules& rules,int attacker,int defender,Outcome outcome,unsigned deaths) {
  auto state=four_seats();
  state.ply=state.no_progress=rules.no_progress_limit-1;
  const Move move{movement_point(1,3,0),movement_point(1,4,0)};
  place_single_case_piece(state,2,move.from,attacker);
  place_single_case_piece(state,kPiecesPerSeat+2,move.to,defender);
  expect_value(is_legal(state,move),"contact test requires legal move");
  const auto info=step(state,move,rules);
  expect_value(info.outcome==outcome && state.no_progress==0 && state.result==Result::Ongoing,
               "collision at boundary must reset clock");
  const unsigned expected=rules.marshal_reveals_flag?deaths:0;
  expect_value(info.revealed_mask==expected,"wrong reveal event");
  for (int viewer=0;viewer<kSeats;++viewer) {
    const auto seen=observe(state,viewer);
    expect_value(seen.revealed_flags==expected && seen.quiet_clock==0,"wrong public event");
    for (int seat=0;seat<kSeats;++seat) {
      const bool revealed=(expected&(1u<<seat))!=0;
      const auto flag=movement_point(seat,5,1), other=movement_point(seat,2,1);
      expect_value(state.flag_revealed[seat]==revealed &&
                   seen.rank_at(flag)==(viewer==seat || revealed?Flag:Unknown) &&
                   seen.rank_at(other)==(viewer==seat?Company:Unknown),"four-dark identity leak or missing flag");
    }
  }
}

inline void fixtures() {
  for (const auto name:{"ruleset-cw","ruleset-selfplay-cw"}) {
    const auto old=profile(name,false), current=profile(name,true);
    expect_value(rules_hash(old)!=rules_hash(current),"rule hash did not change");
    for (const auto& rules:{old,current}) {
      quiet_test(rules,rules.marshal_reveals_flag?71:70);
      // No ordinary rank beats a marshal. A losing attack into a mine is its one-sided loss.
      contact_test(rules,Marshal,Mine,Outcome::DefenderWins,1);
      contact_test(rules,Bomb,Marshal,Outcome::BothRemoved,2);
      contact_test(rules,Marshal,Bomb,Outcome::BothRemoved,1);
      contact_test(rules,Marshal,Marshal,Outcome::BothRemoved,3);
      contact_test(rules,Marshal,Corps,Outcome::AttackerWins,0);
    }
  }
}

inline void route_tests() {
  const auto p=movement_point;
  auto check=[](Move move,int rank,Tags expected,int target=Unknown,int block=kNone) {
    auto state=movement_fixture(0);
    place_single_case_piece(state,1,move.from,rank);
    if (target!=Unknown) place_single_case_piece(state,kPiecesPerSeat+1,move.to,target);
    if (block!=kNone) place_single_case_piece(state,2,block,Company);
    EngineerPaths paths;
    expect_value(is_legal(state,move),"route fixture must be legal");
    const auto actual=classify(state,move,paths);
    if (actual!=expected) throw std::runtime_error("synthetic route "+std::to_string(move.from)+"-"+
        std::to_string(move.to)+" expected "+expected.to_string()+" got "+actual.to_string());
  };
  auto tags=[](std::initializer_list<Type> values) {
    Tags result;
    for (auto value:values) result.set(value);
    return result;
  };
  const auto center=static_cast<uint8_t>(Board::get().at_grid(10,8));
  check({p(0,1,0),p(0,1,1)},Company,tags({Road,EnterCamp}));
  check({p(0,1,1),p(0,1,0)},Company,tags({Road,LeaveCamp,Contact,RoadContact}),Platoon);
  check({p(0,4,3),p(0,5,3)},Platoon,tags({Road,EnterHQ}));
  check({p(0,0,2),center},Engineer,tags({RailOne}));
  check({p(0,0,4),p(1,0,0)},Division,tags({RailOne,RegularArc,EnterEnemy,Contact,RailContact}),Bomb);
  check({p(0,2,4),p(1,3,0)},Company,tags({RegularLong,RegularArc,LongArc,EnterEnemy}));
  check({p(0,2,4),p(1,3,0)},Engineer,tags({EngineerArc,EnterEnemy}));
  check({p(0,0,2),p(2,0,2)},Platoon,tags({RegularLong,RegularCenter,EnterTeam}));
  check({p(0,0,2),p(2,0,2)},Engineer,tags({EngineerCenter,EnterTeam}));
  check({p(0,3,0),p(0,0,2)},Engineer,tags({Turn}));
  // Equal-length detours exist. The core orders center connections before front-row edges.
  check({p(0,4,0),p(0,0,4)},Engineer,tags({Turn,EngineerCenter}));
  check({p(0,4,0),p(0,4,4)},Engineer,tags({Turn,EngineerCenter}),Unknown,p(0,4,2));
}
}
