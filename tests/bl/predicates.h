#pragma once

#include "../r2/diagnostic.h"
#include "../../sim/immediate_win.h"
#include "../../sim/visible_terminal.h"

namespace jq::bl {

enum class Status { Outside, Clear, Trigger, Unknown };

struct Finding {
  Status status=Status::Outside;
  std::optional<Move> alternative;
  std::optional<Move> reply;
  int node=kNone;
};

inline Result victory(int team) {
  return team==0 ? Result::Team0Wins : Result::Team1Wins;
}

inline Finding missed_immediate(const Observation& view,const Rules& rules,Move actual,
                                const std::vector<Move>& legal) {
  const auto exact=visible_terminal_board(view);
  if (!exact) return {};
  const auto win=victory(view.team(view.viewer));
  if (visible_result(exact,actual,rules)==win) return {Status::Clear};
  for (const auto action:legal)
    if (visible_result(exact,action,rules)==win) return {Status::Trigger,action};
  return {};
}

inline Finding missed_dark_immediate(const Observation& view,const Rules& rules,Move actual,
                                     const OpeningMarks& marks) {
  const auto alternative=provable_team_win(view,rules,&marks);
  if (!alternative) return {};
  if (*alternative==actual) return {Status::Clear};
  const auto proof=immediate_win::proof_board(view,&marks);
  expect_value(proof.has_value(),"W1 proof could not be reconstructed");
  return proof->proves(actual,rules)?Finding{Status::Clear}:Finding{Status::Trigger,alternative};
}

// One footprint for each collision result allowed by the public support.
inline std::vector<Observation> footprints(const Observation& view,const Rules& rules,
                                           const r2::Masks& support,Move action) {
  const int target=view.seat_at(action.to);
  const int rank=view.rank_at(action.from);
  const unsigned outcomes=target<0 ? 1u<<int(Outcome::Move) :
      collision_outcome_mask(rank,support[action.to],rules);
  std::vector<Observation> results;
  for (const auto outcome:{Outcome::Move,Outcome::AttackerWins,Outcome::DefenderWins,Outcome::BothRemoved}) {
    if (!(outcomes&(1u<<int(outcome)))) continue;
    auto after=view;
    after.seats[action.from]=kNone;
    after.ranks[action.from]=Unknown;
    if (outcome!=Outcome::DefenderWins) {
      const bool survives=outcome!=Outcome::BothRemoved;
      after.seats[action.to]=static_cast<int8_t>(survives?view.viewer:kNone);
      after.ranks[action.to]=static_cast<int8_t>(survives?rank:Unknown);
    }
    results.push_back(after);
  }
  expect_value(!results.empty(),"BL public collision has no supported footprint");
  return results;
}

inline std::optional<Move> stronger_reply(const Observation& view,const Rules& rules,Move action,int rank) {
  if (view.seat_at(action.to)!=view.viewer) return {};
  int enemy=view.viewer;
  for (int seat=0;seat<kSeats;++seat) {
    enemy=next_seat(enemy,rules);
    if (std::find(std::begin(view.seats),std::end(view.seats),enemy)!=std::end(view.seats)) break;
  }
  if (view.team(enemy)==view.team(view.viewer)) return {};
  std::vector<Move> legal;
  for (int from=0;from<kNodes;++from) {
    if (view.seat_at(from)!=enemy || view.rank_at(from)<=rank) continue;
    legal.clear();
    gen_piece_moves(view,enemy,from,legal);
    for (const auto reply:legal) if (reply.to==action.to) return reply;
  }
  return {};
}

inline Finding exposed_large(const Observation& view,const Rules& rules,const r2::Masks& masks,Move actual,
                             const std::vector<Move>& legal) {
  const int rank=view.rank_at(actual.from);
  if (rank<Division) return {};
  const auto actual_branches=footprints(view,rules,masks,actual);
  std::optional<Move> reply;
  for (const auto& branch:actual_branches) {
    const auto answer=stronger_reply(branch,rules,actual,rank);
    if (!answer || (reply && !(*reply==*answer))) return {Status::Clear};
    reply=answer;
  }
  for (const auto alternative:legal) {
    if (alternative==actual) continue;
    const auto branches=footprints(view,rules,masks,alternative);
    const Move large=alternative.from==actual.from ? alternative : Move{actual.from,actual.from};
    if (std::all_of(branches.begin(),branches.end(),[&](const auto& branch) {
      return branch.seat_at(large.to)==view.viewer && !stronger_reply(branch,rules,large,rank);
    })) return {Status::Trigger,alternative,reply};
  }
  return {Status::Clear};
}

// C7 uses two legal travel steps with frozen blockers and a quiet intermediate square.
inline std::vector<std::pair<int,int>> hq_threats(const Observation& view,const r2::Masks& support) {
  std::vector<std::pair<int,int>> targets;
  for (const int column:{1,3}) {
    const int hq=Board::get().seat_node(view.viewer,5,column);
    for (const int rank:{Platoon,Engineer}) {
      std::vector<int> enemies;
      for (int node=0;node<kNodes;++node) {
        const int seat=view.seat_at(node), known=view.rank_at(node);
        if (seat<0 || view.team(seat)==view.team(view.viewer) ||
            (support[node]&((1u<<Flag)|(1u<<Mine))) || !can_leave_node(known,node) ||
            (known==Engineer)!=(rank==Engineer)) continue;
        enemies.push_back(node);
      }
      if (enemies.empty()) continue;
      const auto paths=r2::flag_paths(view,hq,rank);
      for (const int enemy:enemies) if (paths[enemy]<=2) targets.emplace_back(enemy,hq);
    }
  }
  return targets;
}

inline bool cuts_threat(const Observation& view,const std::pair<int,int>& threat,int defender) {
  const auto [enemy,hq]=threat;
  if (view.seat_at(enemy)==kNone || view.team(view.seat_at(enemy))==view.team(defender)) return true;
  return review_geometry::route_to_flag(view,hq,view.rank_at(enemy)==Engineer?Engineer:Platoon,{enemy})>2;
}

inline Finding neglect_hq(const Observation& view,const Rules& rules,const r2::Masks& support,Move actual,
                         const std::vector<Move>& legal) {
  const auto threats=hq_threats(view,support);
  if (threats.empty()) return {};
  const auto actual_branches=footprints(view,rules,support,actual);
  bool uncertain=false;
  for (const auto& threat:threats) {
    const auto actual_cuts=std::count_if(actual_branches.begin(),actual_branches.end(),[&](const auto& branch) {
      return cuts_threat(branch,threat,view.viewer);
    });
    if (static_cast<size_t>(actual_cuts)==actual_branches.size()) return {Status::Clear};
    uncertain|=actual_cuts!=0;
  }
  if (uncertain) return {Status::Unknown};
  for (const auto& threat:threats) {
    for (const auto action:legal) {
      if (action==actual) continue;
      const auto branches=footprints(view,rules,support,action);
      if (std::all_of(branches.begin(),branches.end(),[&](const auto& branch) {
        return cuts_threat(branch,threat,view.viewer);
      })) return {Status::Trigger,action,{},threat.first};
    }
  }
  return {Status::Clear};
}

}  // namespace jq::bl
