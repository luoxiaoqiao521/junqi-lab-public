#pragma once

#include "seat_episode.h"
#include <sstream>

namespace jq {
struct ArenaPublicEvent {
  int ply, actor, from, to, collision, reveal, retired, skipped;
};

inline ArenaPublicEvent arena_public_event(int ply,const StepInfo& e) {
  return {ply,e.seat,e.move.from,e.move.to,int(e.outcome),e.revealed_mask,e.eliminated_mask,e.skipped_mask};
}

template<typename T>
void arena_numbers(std::ostream& out,const T* values,int length) {
  out << '[';
  for (int i=0;i<length;++i) {
    if (i) out << ',';
    out << int(values[i]);
  }
  out << ']';
}

inline void arena_event_json(std::ostream& out,const ArenaPublicEvent& e) {
  const int fields[]={e.ply,e.actor,e.from,e.to,e.collision,e.reveal,e.retired,e.skipped};
  arena_numbers(out,fields,8);
}

// The caller gives an observation from seat_decision and public steps only.
inline std::string arena_development_turn(const SeatDecision& d,
                                          const std::vector<ArenaPublicEvent>& events,
                                          int episode) {
  const auto& view=d.observation;
  if (episode<=0 || view.viewer!=view.turn || events.size()>8 || int(events.size())>view.ply)
    throw std::invalid_argument("invalid development turn");
  std::ostringstream w;
  w<<"{\"version\":1,\"episode\":"<<episode<<",\"actor\":"<<view.viewer
   <<",\"ply\":"<<view.ply<<",\"quiet\":"<<view.quiet_clock
   <<",\"visible_flags\":"<<int(view.revealed_flags)<<",\"seats\":";
  arena_numbers(w,view.seats,kNodes);
  w<<",\"ranks\":";
  arena_numbers(w,view.ranks,kNodes);
  w<<",\"legal\":[";
  bool comma=false;
  for (const auto move:d.actions) {
    if (comma) w<<',';
    comma=true;
    w<<'['<<int(move.from)<<','<<int(move.to)<<']';
  }
  w<<"],\"events\":[";
  int next=view.ply-int(events.size())+1;
  comma=false;
  for (const auto& e:events) {
    if (e.ply!=next++) throw std::invalid_argument("event window is not contiguous");
    if (comma) w<<',';
    comma=true;
    arena_event_json(w,e);
  }
  w<<"]}";
  return w.str();
}
}
