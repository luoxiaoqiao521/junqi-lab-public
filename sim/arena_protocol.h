#pragma once
#include <iostream>
#include "arena_development_turn.h"
#include "config.h"
#include "decision.h"
#include "../core/layout.h"

namespace jq {
inline Json arena_read() {
  std::string line;
  if (!std::getline(std::cin,line) || line.size()>262144)
    throw std::runtime_error("missing or oversized arena line");
  return parse_json(line);
}

inline Move arena_move(const Json& input) {
  if (input.type!='a' || input.array.size()!=2)
    throw std::runtime_error("invalid arena move shape");
  const int from=input.array[0].integer(), to=input.array[1].integer();
  if (from<0 || from>=kNodes || to<0 || to>=kNodes)
    throw std::runtime_error("invalid arena move node");
  return {uint8_t(from),uint8_t(to)};
}

inline void arena_own_opening(std::ostream& out,const State& opening,int seat) {
  out<<'[';
  for (int slot=0;slot<kPiecesPerSeat;++slot) {
    const int node=layout_slot_node(seat,slot);
    if (slot) out<<',';
    out<<'['<<node<<','<<int(opening.rank_at[node])<<']';
  }
  out<<']';
}

inline void arena_referee_init(const State& state,const Rules& rules,int episode,
                               const std::string& rule_text,const std::string& protocols) {
  const int order[]={0,next_seat(0,rules),2,next_seat(2,rules)};
  std::cout<<"{\"type\":\"init\",\"version\":1,\"episode\":"<<episode
           <<",\"match_kind\":\"four-dark\",\"observation\":\"own-and-public-result-only\",\"turn_order\":";
  arena_numbers(std::cout,order,4);
  std::cout<<",\"first_actor\":"<<int(state.to_move)<<",\"rules\":"
           <<dump_json(parse_json(rule_text).at("experimental"))<<','; board_json(std::cout);
  // Trusted referee-to-runner transport. Never forward these packets to a player.
  if (protocols.find('2')!=std::string::npos) {
    std::cout<<",\"own_openings\":[";
    for (int seat=0;seat<kSeats;++seat) {
      if (seat) std::cout<<',';
      if (protocols[seat]=='2') arena_own_opening(std::cout,state,seat);
      else std::cout<<"null";
    }
    std::cout<<']';
  }
  std::cout<<'}'<<std::endl;
}

inline void arena_play(State& state,const Rules& rules,int episode) {
  while (state.result==Result::Ongoing) {
    const auto decision=seat_decision(state);
    std::cout<<arena_development_turn(decision,{},episode)<<std::endl;
    const auto input=arena_read();
    if (input.type!='o' || input.object.size()!=3 || input.at("episode").integer()!=episode ||
        input.at("ply").integer()!=state.ply)
      throw std::runtime_error("referee input does not match current arena turn");
    const auto move=arena_move(input.at("move"));
    if (std::find(decision.actions.begin(),decision.actions.end(),move)==decision.actions.end() ||
        !is_legal(state,move))
      throw std::runtime_error("arena move rejected by referee");
    const auto info=step(state,move,rules);
    std::cout<<"{\"type\":\"step\",\"event\":";
    arena_event_json(std::cout,arena_public_event(state.ply,info));
    std::cout<<",\"result\":"<<int(state.result)<<",\"end_reason\":\""
             <<end_names[int(info.end_reason)]<<"\"}"<<std::endl;
  }
}

inline void arena_referee(const char* rule_path,const char* observation_path,
                          const std::string& seed_text,const std::string& episode_text,
                          const std::string& protocols="1111") {
  if (protocols.size()!=kSeats || protocols.find_first_not_of("12")!=std::string::npos)
    throw std::runtime_error("invalid arena seat protocols");
  const auto rule_text=read_text(rule_path);
  Rules rules;
  std::string error;
  if (!parse_rules(rule_text,rules,error)) throw std::runtime_error(error);
  if (validate_observation(read_text(observation_path),rules)!=IdentityVisibility::OwnAndPublic ||
      rules.truncation_cap>3000)
    throw std::runtime_error("arena requires bounded own-and-public rules");
  uint64_t seed=0;
  const auto [end,ec]=std::from_chars(seed_text.data(),seed_text.data()+seed_text.size(),seed);
  const int episode=parse_json(episode_text).integer();
  if (ec!=std::errc{} || end!=seed_text.data()+seed_text.size() || episode<1)
    throw std::runtime_error("invalid arena seed or episode");
  Rng layout(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  for (auto& seat:layouts) generate_layout(seat,layout);
  const int first=rules.random_first_seat ? int(layout.below(kSeats)) : 0;
  State state;
  init_state(state,layouts,first,rules);
  arena_referee_init(state,rules,episode,rule_text,protocols);
  arena_play(state,rules,episode);
}

inline DecisionKind arena_kind(const std::string& name) {
  if (name=="flag-route") return DecisionKind::FlagRoute;
  if (name=="random") return DecisionKind::Random;
  if (name=="heuristic-1") return DecisionKind::Heuristic;
  if (name=="heuristic-2") return DecisionKind::CollisionHeuristic;
  if (name=="heuristic-3") return DecisionKind::TerminalHeuristic;
  throw std::runtime_error("unknown native arena player");
}

inline Observation arena_observation(const Json& turn) {
  Observation view;
  view.viewer=view.turn=turn.at("actor").integer();
  view.ply=turn.at("ply").integer();
  view.quiet_clock=turn.at("quiet").integer();
  view.revealed_flags=uint8_t(turn.at("visible_flags").integer());
  const auto& seats=turn.at("seats");
  const auto& ranks=turn.at("ranks");
  if (view.viewer<0 || view.viewer>=kSeats || seats.array.size()!=kNodes || ranks.array.size()!=kNodes)
    throw std::runtime_error("invalid arena observation");
  for (int n=0;n<kNodes;++n) {
    const int seat=seats.array[n].integer(), rank=ranks.array[n].integer();
    if (seat<kNone || seat>=kSeats || rank<Unknown || rank>=RankCount)
      throw std::runtime_error("invalid arena cell");
    view.seats[n]=int8_t(seat);
    view.ranks[n]=int8_t(rank);
  }
  return view;
}

inline void arena_player(const std::string& name) {
  const auto kind=arena_kind(name);
  const auto init=arena_read();
  const int actor=init.at("seat").integer(), episode=init.at("episode").integer();
  const int version=init.at("version").integer();
  if (init.at("type").str()!="init" || (version!=1 && version!=2) || actor<0 || actor>=kSeats)
    throw std::runtime_error("invalid arena init");
  Rules rules;
  std::string error;
  if (!parse_rules("{\"schema_version\":2,\"runnable\":true,\"experimental\":"+
                   dump_json(init.at("rules"))+"}",rules,error))
    throw std::runtime_error(error);
  // Tiebreak streams are fixed per physical seat and independent of the layout seed.
  Rng rng(7001+actor);
  for (;;) {
    const auto message=arena_read();
    const auto type=message.at("type").str();
    if (message.at("episode").integer()!=episode || message.at("version").integer()!=version)
      throw std::runtime_error("wrong arena episode or version");
    if (type=="match_end") return;
    if (type!="turn" || message.at("actor").integer()!=actor) throw std::runtime_error("wrong arena seat");
    const auto view=arena_observation(message);
    const DecisionScorer scorer(view,rules,kind);
    Move selected;
    if (!scorer.choose(rng,selected)) throw std::runtime_error("arena baseline has no move");
    std::cout<<"{\"type\":\"act\",\"version\":"<<version<<",\"episode\":"<<episode<<",\"actor\":"<<actor
             <<",\"ply\":"<<view.ply<<",\"move\":["<<int(selected.from)<<','<<int(selected.to)<<"]}"<<std::endl;
  }
}
}
