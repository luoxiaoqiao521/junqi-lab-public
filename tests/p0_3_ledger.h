#pragma once
#include "p0_3_windows.h"

namespace p0 {
enum class Settlement { Win, Draw, CounterLoss, Truncated, NoHit };
constexpr const char* settlements[]{"win","natural_draw","counter_loss","truncated","no_hit"};

inline Settlement settle(int team,Result result) {
  if (team<0) return Settlement::NoHit;
  if (result==Result::Draw) return Settlement::Draw;
  if (result==Result::Truncated) return Settlement::Truncated;
  expect_value(result==Result::Team0Wins || result==Result::Team1Wins,"window settlement needs final game");
  return (team==0 ? result==Result::Team0Wins : result==Result::Team1Wins) ? Settlement::Win : Settlement::CounterLoss;
}

struct Score {
  int n=0, twice_points=0, unknown=0;
  void add(Settlement result) {
    if (result==Settlement::NoHit) return;
    ++n;
    twice_points+=result==Settlement::Win ? 2 : result==Settlement::Draw ? 1 : 0;
    unknown+=result==Settlement::Truncated;
  }
  std::pair<double,double> bounds() const {
    expect_value(n>0,"score bounds need a hit");
    const double lower=twice_points/(2.0*n);
    return {lower,lower+static_cast<double>(unknown)/n};
  }
};

struct WindowRecord {
  int roots=0, first=-1, team=kNone, setbacks=0;
  bool degraded=false;
  uint64_t key=0;

  void lock(int ply,int actor_team,uint64_t public_key) {
    ++roots;
    if (first>=0) return;
    first=ply;
    team=actor_team;
    key=public_key;
  }
};

inline uint64_t position_key(const Observation& shared,const bool* out,const Rules& rules) {
  auto key=rules_hash(rules,shared.match);
  key=fnv1a(shared.seats,sizeof(shared.seats),key);
  key=fnv1a(shared.ranks,sizeof(shared.ranks),key);
  const int context[]{shared.turn,shared.quiet_clock,shared.revealed_flags};
  key=fnv1a(context,sizeof(context),key);
  return fnv1a(out,kSeats*sizeof(bool),key);
}

struct Ledger {
  std::array<WindowRecord,WindowCount> rows{};
  inline static constexpr int thresholds[]{6,10,15,20};
  std::array<int,4> small_roots{};
  int plies=0, first_exit=0, first_exit_pieces=-1, w3_entry_pieces=-1;
  int minimum=kPieces, final_pieces=-1, played_win=0, missed_win=0, oracle_roots=0, oracle_wins=0;
  Result result=Result::Ongoing;
  EndReason reason=EndReason::None;

  void root(const Scan& scan,const Observation& shared,const bool* out,const Rules& rules) {
    expect_value(shared.viewer==kNone && shared.ply==plies,"expected next public root");
    const int pieces=piece_count(shared);
    minimum=std::min(minimum,pieces);
    for (size_t i=0;i<small_roots.size();++i) small_roots[i]+=pieces<=thresholds[i];
    const auto key=position_key(shared,out,rules);
    const int team=shared.team(shared.turn);
    for (int w=0;w<WindowCount;++w) if (scan.hit[w]) {
      if (w>=Negative && rows[W3].first!=shared.ply) ++rows[w].roots;
      else rows[w].lock(shared.ply,team,key);
    }
    if (rows[W3].first==shared.ply) w3_entry_pieces=pieces;
    oracle_roots+=scan.small_singletons;
    oracle_wins+=scan.oracle_win;
  }

  void record(const Scan& scan,const bool* out,const StepInfo& event,const State& after) {
    ++plies;
    expect_value(plies==after.ply,"unexpected event sequence");
    if (scan.hit[W1]) {
      const bool selected=std::find(scan.winning_actions.begin(),scan.winning_actions.end(),event.move)!=scan.winning_actions.end();
      played_win+=selected;
      missed_win+=!selected;
      if (selected) expect_value(settle(team_of(event.seat),after.result)==Settlement::Win,"certified W1 action did not win");
    }
    const auto shared=observe(after,kNone);
    final_pieces=piece_count(shared);
    minimum=std::min(minimum,final_pieces);
    if (event.eliminated_mask && !first_exit) {
      first_exit=plies;
      first_exit_pieces=final_pieces;
    }
    result=after.result;
    reason=event.end_reason;
    if (result!=Result::Ongoing) return;
    for (auto& row:rows) {
      if (row.first<0 || row.first>=plies-1) continue;
      row.setbacks+=team_of(event.seat)==row.team &&
                    (event.outcome==Outcome::DefenderWins || event.outcome==Outcome::BothRemoved);
      const auto active=[&](const bool* flags,int team){return review_taxonomy::bit_count(active_team(shared,flags,team));};
      row.degraded|=active(out,row.team)==2 && active(out,1-row.team)==1 &&
                    active(after.out,row.team)==1 && active(after.out,1-row.team)==1;
    }
  }

  void write(std::ostream& out) const {
    out << "{\"plies\":" << plies << ",\"result\":" << static_cast<int>(result)
        << ",\"no_progress_draw\":" << (reason==EndReason::NoProgressDraw)
        << ",\"first_exit\":" << first_exit << ",\"first_exit_pieces\":" << first_exit_pieces
        << ",\"w3_entry_pieces\":" << w3_entry_pieces << ",\"final_pieces\":" << final_pieces
        << ",\"minimum\":" << minimum << ",\"w1_played\":" << played_win << ",\"w1_missed\":" << missed_win
        << ",\"oracle_roots\":" << oracle_roots << ",\"oracle_wins\":" << oracle_wins << ",\"small_roots\":[";
    for (size_t i=0;i<small_roots.size();++i) out << (i?",":"") << small_roots[i];
    out << "],\"windows\":{";
    for (int w=0;w<WindowCount;++w) {
      const auto& row=rows[w];
      out << (w?",":"") << '"' << windows[w] << "\":{\"roots\":" << row.roots
          << ",\"first\":" << row.first << ",\"key\":\"" << row.key
          << "\",\"result\":\"" << settlements[static_cast<int>(settle(row.team,result))]
          << "\",\"setbacks\":" << row.setbacks << ",\"degraded\":" << row.degraded << '}';
    }
    out << "}}\n";
  }
};
}
