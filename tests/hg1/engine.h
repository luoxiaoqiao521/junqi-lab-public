#pragma once
#include "../../sim/archive_review.h"
#include "../replay_qh_wire.h"
#include <algorithm>
#include <string_view>

namespace hg1 {
using namespace jq;
using Layouts=int8_t[kSeats][kPiecesPerSeat];
using QhEvent=std::array<int,4>;

struct Profile {
  std::string rt,ot;
  Rules rules;

  Profile() : rt(read_text("config/ruleset-selfplay-cw-v2.json")),
              ot(dump_json(parse_json(read_text("config/observation-reveal.json")))) {
    std::string error;
    expect_value(parse_rules(rt,rules,error) && !rules.ccw && rules.eliminate_exhausted_movers &&
                 validate_observation(ot,rules)==IdentityVisibility::OwnAndPublic,"invalid profile");
  }

  State initial(const Layouts& layouts,int first) const {
    // Validate in memory via the native replay entry. No referee log on disk.
    std::ostringstream header;
    write_header(header,0,rules,rt,ot,first,layouts);
    Rules checked;
    return replay_initial(parse_json(header.str()),checked);
  }
};

constexpr size_t row_size=8+2*kNodes;

// This is the only position serializer. Its arguments exclude the referee,
// other seats' views, the current move's outcome and all future information.
inline std::string encode(const Observation& view,Move played) {
  std::vector<Move> legal;
  gen_moves(view,view.viewer,legal);
  if(view.viewer!=view.turn || view.match!=MatchKind::FourSeats ||
     std::count(legal.begin(),legal.end(),played)!=1) throw std::logic_error("observation legality");
  for(int n=0;n<kNodes;++n) {
    const int owner=view.seat_at(n),rank=view.rank_at(n);
    if(owner==view.viewer || rank==Unknown) continue;
    if(owner<0 || rank!=Flag || !(view.revealed_flags&(1u<<owner)))
      throw std::logic_error("private rank");
  }
  std::string row;
  row.reserve(row_size);
  for(int x:{view.ply,view.quiet_clock}) {
    if(x<0 || x>65535) throw std::logic_error("counter overflow");
    row.push_back(char(x&255));
    row.push_back(char(x>>8));
  }
  row.push_back(char(view.viewer));
  row.push_back(char(view.revealed_flags));
  row.append(reinterpret_cast<const char*>(view.seats),kNodes);
  row.append(reinterpret_cast<const char*>(view.ranks),kNodes);
  row.push_back(char(played.from));
  row.push_back(char(played.to));
  return row;
}

struct Trace {
  std::string issue,rows;
  bool archive_end=false;

  bool ok() const { return issue.empty() && !rows.empty(); }

  void reject(std::string reason) {
    if(issue.empty()) issue=std::move(reason);
    rows.clear(); // Never return a legal prefix of an excluded game.
  }

  void play(State& game,int from,int to,const Rules& rules) {
    if(game.result!=Result::Ongoing) return reject("past_terminal");
    if(from<0 || to<0) return reject("coordinate");
    State before;
    StepInfo info;
    const Move move{uint8_t(from),uint8_t(to)};
    if(!apply_checked(game,move,rules,before,info)) {
      if(game.seat_at[from]==kNone) return reject("empty_origin");
      return reject(game.seat_at[from]==game.to_move?"illegal_move":"turn");
    }
    rows+=encode(observe(before,before.to_move,IdentityVisibility::OwnAndPublic),move);
  }

  void finish(const State& game) {
    if(game.result==Result::Ongoing) reject("nonterminal");
    if(game.result==Result::Truncated) reject("truncated");
    if(issue.empty() && (!game.ply || rows.size()!=size_t(game.ply)*row_size))
      throw std::logic_error("incomplete export");
  }
};

inline Trace qh(const Layouts& layouts,const std::vector<QhEvent>& events,const Profile& profile) {
  Trace trace;
  for(const auto& layout:layouts) if(!valid_layout(layout)) {
    trace.reject("deployment");
    return trace;
  }
  if(events.empty() || events.front()[0]>16) {
    trace.reject("unknown_control");
    return trace;
  }
  const int origin=point(events.front()[0],events.front()[1]);
  if(origin<0 || Board::get().node(origin).seat<0) {
    trace.reject("origin");
    return trace;
  }
  State state=profile.initial(layouts,Board::get().node(origin).seat);
  for(const auto& e:events) {
    if(e[0]>16) trace.reject("unknown_control");
    else trace.play(state,point(e[0],e[1]),point(e[2],e[3]),profile.rules);
    if(!trace.issue.empty()) break;
  }
  trace.finish(state);
  return trace;
}

inline const char* archive_issue(std::string_view message) {
  if(message.find("collision differs")!=message.npos) return "collision";
  if(message.find("reveal")!=message.npos) return "reveal";
  if(message.find("flag")!=message.npos) return "flag_retirement";
  if(message.find("no-move")!=message.npos) return "no_move_retirement";
  if(message.find("illegal")!=message.npos) return "archive_move";
  return "archive_control";
}

inline void compare(Trace& trace,const State& game,const ArchiveReview& archive) {
  if(!trace.issue.empty()) return;
  const auto& a=archive.state;
  for(int s=0;s<kSeats;++s) {
    if(game.out[s]==a.out[s]) continue;
    if(game.out[s]) return trace.reject("core_retirement");
    const auto reason=archive.last.exit_reason[s];
    if(reason==ExitReason::NoLegalMove) return trace.reject("no_move_retirement");
    if(reason==ExitReason::FlagRemoved) return trace.reject("flag_retirement");
    return trace.reject("other_retirement");
  }
  if(!std::equal(std::begin(game.id_at),std::end(game.id_at),a.id_at))
    return trace.reject("occupancy");
  if(archive.ended) {
    if(a.result==Result::Truncated) trace.reject("unresolved_end");
    else if(a.result!=game.result)
      trace.reject(a.result==Result::Draw?"draw_mismatch":"result_mismatch");
  } else if(game.result==Result::Ongoing && game.to_move!=a.to_move) {
    const bool skipped=std::any_of(archive.controls.begin(),archive.controls.end(),
        [&](const auto& event){return event[0]==a.ply && event[2]==2;});
    trace.reject(skipped?"recorded_skip":"turn");
  }
}

inline Trace qq(const ArchiveRows& raw,const Profile& profile) {
  Trace trace;
  ArchiveReview archive;
  archive.render_frames=false;
  State game=profile.initial(raw.layouts,archive_first_seat(raw));
  archive.state=game;
  // The archive can impose external retirements, skips and agreed draws.
  // Track it separately. Never copy such overrides into the training game.
  try {
    for(int i=0;i<raw.entries;++i) {
      const auto row=raw.row(i);
      if(raw.byte(row)==245) {
        archive.control(raw,row,i+1,profile.rules);
        continue;
      }
      expect_value(raw.byte(row)==95,"unknown record");
      compare(trace,game,archive);
      if(trace.issue.empty()) trace.play(game,raw.point(row+2),raw.point(row+4),profile.rules);
      archive.play(raw,row,i+1,profile.rules);
    }
    archive.emit();
    trace.archive_end=archive.ended && archive.state.result!=Result::Truncated;
    if(!archive.ended) trace.reject("missing_end");
    compare(trace,game,archive);
  } catch(const std::runtime_error& error) {
    trace.reject(archive_issue(error.what()));
  }
  trace.finish(game);
  return trace;
}
}
