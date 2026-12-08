#pragma once
#include "../sim/review_taxonomy.h"
#include "../sim/public_flag_reply.h"

namespace p0 {
using namespace jq;
using review_taxonomy::Masks;

enum Window { W1, W2, W2a, W2b, W2Disjoint, Compatible, Unpinned, W3, Negative, Balanced, Positive, WindowCount };
constexpr const char* windows[]{"W1","W2","W2a","W2b","W2_without_W1","compatible_flag","unpinned_flag",
                               "W3","W3_lt0","W3_0to4","W3_ge5"};
constexpr unsigned immobile=(1u<<Flag)|(1u<<Mine);
constexpr unsigned outcome_bit(Outcome outcome) { return 1u<<static_cast<unsigned>(outcome); }

inline unsigned active_team(const Observation& view,const bool* out,int team) {
  unsigned active=0;
  for (int seat=0;seat<kSeats;++seat)
    if (!out[seat] && view.team(seat)==team) active|=1u<<seat;
  return active;
}

inline bool quiet_draw(const Observation& view,Outcome outcome,const Rules& rules) {
  const bool ticks=outcome==Outcome::Move || (rules.reset_on_capture_only && outcome==Outcome::DefenderWins);
  return rules.no_progress_limit>0 && (ticks ? view.quiet_clock+1 : 0)>=rules.no_progress_limit;
}

inline bool actor_has_other_mover(const Observation& view,int except) {
  for (int node=0;node<kNodes;++node)
    if (node!=except && view.seat_at(node)==view.viewer && can_leave_node(view.rank_at(node),node))
      return true;
  return false;
}

inline bool proven_flag_removal(unsigned domain,unsigned outcomes,const Rules& rules) {
  return rules.flag_eliminates && domain==(1u<<Flag) && outcomes && !(outcomes&outcome_bit(Outcome::DefenderWins));
}

inline bool proven_exhaustion(const Observation& view,const Masks& ranks,Move move,unsigned outcomes,
                              const Rules& rules) {
  if (!rules.eliminate_exhausted_movers || !outcomes || (outcomes&outcome_bit(Outcome::DefenderWins))) return false;
  const int enemy=view.seat_at(move.to);
  for (int node=0;node<kNodes;++node) {
    if (node==move.to || view.seat_at(node)!=enemy || Board::get().node(node).kind==NodeKind::HQ) continue;
    if (!ranks[node] || (ranks[node]&~immobile)) return false;
  }
  return true;
}

inline bool survives_exhaustion(const Observation& view,Move move,unsigned outcomes,unsigned friendly) {
  return review_taxonomy::bit_count(friendly)==2 || actor_has_other_mover(view,move.from) ||
         (outcomes==outcome_bit(Outcome::AttackerWins) && can_leave_node(view.rank_at(move.from),move.to));
}

inline void erase_piece(Observation& view,int node) {
  view.seats[node]=kNone;
  view.ranks[node]=Unknown;
}

inline void erase_seat(Observation& view,OpeningMarks& marks,int seat) {
  for (int node=0;node<kNodes;++node) if (view.seat_at(node)==seat) {
    erase_piece(view,node);
    marks.ranks[node]=0;
    marks.moved[node]=false;
    marks.origin[node]=0;
  }
}

inline FlagReply projected_elimination(Observation view,OpeningMarks marks,const bool* out,Move move,
                                       Outcome outcome,const Rules& rules) {
  const int actor=view.viewer, removed=view.seat_at(move.to), ally=(actor+2)%kSeats;
  const int enemy=(removed+2)%kSeats;
  view=project_quiet(view,move);
  if (outcome==Outcome::BothRemoved) erase_piece(view,move.to);
  marks.advance(move,outcome,view);
  erase_seat(view,marks,removed);
  if (rules.eliminate_exhausted_movers && !actor_has_other_mover(view,kNone)) {
    if (out[ally]) return FlagReply::Risk;
    erase_seat(view,marks,actor);
  }
  if (view.ply+1>=rules.truncation_cap || quiet_draw(view,outcome,rules)) return FlagReply::Unresolved;

  const auto known=friendly_flag_slots(view);
  for (int seat=next_seat(actor,rules);seat!=actor;seat=next_seat(seat,rules)) {
    if (seat==ally && !out[ally] && reply_mobility(view,marks,seat,known,rules).certain) return FlagReply::Clear;
    if (seat!=enemy) continue;
    const auto reply=reply_mobility(view,marks,seat,known,rules);
    if (reply.flag_capture) return FlagReply::Risk;
    return reply.certain ? FlagReply::Clear : FlagReply::Unresolved;
  }
  return FlagReply::Unresolved;
}

inline bool all_clear(const Observation& proven,const OpeningMarks& marks,const bool* out,Move move,
                      unsigned outcomes,const Rules& rules) {
  for (const auto outcome:{Outcome::AttackerWins,Outcome::BothRemoved})
    if ((outcomes&outcome_bit(outcome)) &&
        projected_elimination(proven,marks,out,move,outcome,rules)!=FlagReply::Clear) return false;
  return true;
}

struct Scan {
  std::bitset<WindowCount> hit;
  std::vector<Move> winning_actions;
  bool small_singletons=false, oracle_win=false;
};

inline void scan_eliminations(Scan& scan,const Observation& view,const Observation& proven, const OpeningMarks& marks,
                              const Masks& ranks,const bool* out,const Rules& rules,unsigned friendly,unsigned enemies) {
  const auto enemy_count=review_taxonomy::bit_count(enemies);
  if (!enemy_count) return;
  std::vector<Move> legal;
  gen_moves(view,view.viewer,legal);
  for (const auto move:legal) {
    const int target=view.seat_at(move.to);
    if (target<0 || !(enemies&(1u<<target))) continue;
    const auto outcomes=collision_outcome_mask(view.rank_at(move.from),ranks[move.to],rules);
    const bool flag=proven_flag_removal(ranks[move.to],outcomes,rules);
    const bool exhausted=proven_exhaustion(view,ranks,move,outcomes,rules);
    if (!flag && !exhausted) continue;
    if (enemy_count==1 && !(rules.draw_before_win && quiet_draw(view,Outcome::AttackerWins,rules)) &&
        (flag || survives_exhaustion(view,move,outcomes,friendly))) scan.winning_actions.push_back(move);
    if (enemy_count==2 && !scan.hit[W2a] && all_clear(proven,marks,out,move,outcomes,rules)) scan.hit.set(W2a);
  }
  scan.hit.set(W1,!scan.winning_actions.empty());
}

inline void scan_flag_routes(Scan& scan,const Observation& proven,const Masks& ranks,unsigned enemies,
                             const Rules& rules) {
  const auto plan=review_taxonomy::flag_plan(proven,ranks,rules);
  const auto& board=Board::get();
  for (int hq=0;hq<kNodes;++hq) {
    const int owner=proven.seat_at(hq);
    if (owner<0 || !(enemies&(1u<<owner)) || board.node(hq).kind!=NodeKind::HQ || plan.hops[hq]>2) continue;
    const auto& adjacent=board.road(hq);
    if (std::any_of(adjacent.begin(),adjacent.end(),[&](int near) {
      return proven.seat_at(near)==owner && (ranks[near]&(1u<<Mine));
    })) continue;
    scan.hit.set(Compatible);
    scan.hit.set(ranks[hq]==(1u<<Flag) ? W2b : Unpinned);
  }
  scan.hit.set(W2,scan.hit[W2a] || scan.hit[W2b]);
  scan.hit.set(W2Disjoint,scan.hit[W2] && !scan.hit[W1]);
}

inline void scan_oracle(Scan& scan,const Observation& proven,const bool* out,const Rules& rules) {
  if (!review_taxonomy::small_root(proven)) return;
  auto exact=visible_terminal_board(proven);
  if (!exact) return;
  scan.small_singletons=true;
  std::copy_n(out,kSeats,exact->out);
  try {
    const int win_for_actor=proven.team(proven.turn)==0 ? 1 : -1;
    scan.oracle_win=review_endgame::EndgameSolver(rules,{true,false,8192}).value(*exact)==win_for_actor;
  } catch (const review_endgame::Inconclusive&) {
    // The node budget or a referee truncation may prevent an exact answer.
  } catch (const std::invalid_argument&) {
    // The oracle rejects positions outside its admissible domain.
  }
}

inline int piece_count(const Observation& view) {
  return static_cast<int>(std::count_if(std::begin(view.seats),std::end(view.seats),[](int seat){return seat>=0;}));
}

inline Scan classify(const Observation& view,const OpeningMarks& known,const bool* out,const Rules& rules) {
  expect_value(view.match==MatchKind::FourSeats && view.viewer==view.turn,"expected acting four-dark view");
  Scan scan;
  const int team=view.team(view.viewer);
  const unsigned friendly=active_team(view,out,team), enemies=active_team(view,out,1-team);
  const auto ranks=review_taxonomy::rank_masks(view,&known);
  const auto proven=review_taxonomy::singleton_view(view,ranks);
  scan_eliminations(scan,view,proven,known,ranks,out,rules,friendly,enemies);
  scan_flag_routes(scan,proven,ranks,enemies,rules);
  if (review_taxonomy::bit_count(friendly)==2 && review_taxonomy::bit_count(enemies)==1) {
    int net=0;
    for (const int seat:view.seats) if (seat>=0) net+=view.team(seat)==team ? 1 : -1;
    scan.hit.set(W3);
    scan.hit.set(net<0 ? Negative : net<5 ? Balanced : Positive);
  }
  scan_oracle(scan,proven,out,rules);
  return scan;
}
}
