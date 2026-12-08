#pragma once
#include "decision.h"
#include "review_endgame.h"
#include "review_geometry.h"
#include <optional>

namespace jq::review_taxonomy {
using Masks=std::array<unsigned,kNodes>;

inline OpeningMarks public_support(const State& state,const PublicReplyHistory& history) {
  auto view=observe(state,kNone);
  view.viewer=view.turn;
  return history.for_actor(view,history.marks());
}

inline Masks rank_masks(const Observation& view,const OpeningMarks* marks) {
  Masks masks{};
  for (int n=0;n<kNodes;++n) if (view.seat_at(n)>=0)
    masks[n]=marks ? compatible_rank_mask(view,*marks,n) :
        view.rank_at(n)==Unknown ? all_evidence_ranks : 1u<<view.rank_at(n);
  return masks;
}

inline unsigned bit_count(unsigned mask) {
  unsigned n=0;
  for (;mask;mask&=mask-1) ++n;
  return n;
}

inline Observation singleton_view(Observation view,const Masks& masks) {
  for (int n=0;n<kNodes;++n) {
    if (bit_count(masks[n])!=1) continue;
    for (int rank=Flag;rank<RankCount;++rank)
      if (masks[n]==(1u<<rank)) view.ranks[n]=static_cast<int8_t>(rank);
  }
  return view;
}

struct Ranking {
  int extra_bits=0, gap_targets=0, legal=0;
  int human_expected=0;
  bool human_error=false, stock_error=false;
};

inline Ranking rank_actions(const Observation& view,const Rules& rules,Move chosen,
                            const OpeningMarks& known,const Masks& available,const Masks& used,
                            const OpeningPrior& prior) {
  const FlagObjective objective(view);
  std::vector<Move> legal;
  gen_moves(view,view.viewer,legal);
  expect_value(std::find(legal.begin(),legal.end(),chosen)!=legal.end(),"review move is not legal in the actor view");
  Ranking rank;
  rank.legal=static_cast<int>(legal.size());
  const auto human=objective.score(view,chosen,rules,&known,&prior);
  const auto stock=objective.score(view,chosen,rules,&known);
  if (unknown_enemy_contact(view,chosen)) rank.human_expected=human.exposure;
  else if (view.seat_at(chosen.to)>=0)
    rank.human_expected=flag_collision_value(resolve(view.rank_at(chosen.from),view.rank_at(chosen.to),rules));
  std::bitset<kNodes> checked;
  for (auto move : legal) {
    if (move==chosen) continue;
    rank.human_error|=objective.score(view,move,rules,&known,&prior).total()>human.total();
    rank.stock_error|=objective.score(view,move,rules,&known).total()>stock.total();
  }
  for (auto move : legal) {
    if (!unknown_enemy_contact(view,move) || checked.test(move.to)) continue;
    checked.set(move.to);
    const unsigned extra=bit_count(used[move.to]&~available[move.to]);
    rank.gap_targets+=extra!=0;
    rank.extra_bits+=static_cast<int>(extra);
  }
  return rank;
}

enum class MineLabel {None, Excluded, Forced, Avoidable, PricedIn, Uncovered};
inline const char* mine_name(MineLabel label) {
  constexpr const char* names[]{"none","evidence_excluded","forced","avoidable","priced_in","uncovered"};
  return names[static_cast<int>(label)];
}

inline MineLabel mine_label(bool mine,int attacker,Outcome outcome,unsigned possible,int legal,
                            int expected,bool planning_error,bool uncertainty_cost) {
  if (!mine) return MineLabel::None;
  if (!(possible&(1u<<Mine))) return MineLabel::Excluded;
  if (legal==1) return MineLabel::Forced;
  if (attacker==Engineer || attacker==Bomb || outcome!=Outcome::DefenderWins) return MineLabel::Uncovered;
  if (expected<0 && planning_error) return MineLabel::Avoidable;
  if (expected>0 && uncertainty_cost) return MineLabel::PricedIn;
  return MineLabel::Uncovered;
}

struct Flags {
  std::array<int,kNodes> hops;
  int min_hops, roles=0, clear_routes=0;
};

inline Flags flag_plan(const Observation& view,const Masks& ranks,const Rules& rules) {
  using namespace review_geometry;
  auto hops=flag_routes(view,rules,[&](int n){return (ranks[n]&(1u<<Flag))!=0;});
  Flags result{hops,*std::min_element(hops.begin(),hops.end())};
  const auto& board=Board::get();
  for (int n=0;n<kNodes;++n) {
    const int owner=view.seat_at(n), rank=view.rank_at(n);
    if (owner<0) continue;
    if (view.team(owner)==view.team(view.viewer) && rank!=Unknown && can_leave_node(rank,n) &&
        resolve(rank,Flag,rules)!=Outcome::DefenderWins)
      result.roles|=rank==Engineer ? 1 : rank==Bomb ? 2 : 4;
    if (hops[n]>=unreachable) continue;
    const auto& adjacent=board.road(n);
    result.clear_routes+=std::none_of(adjacent.begin(),adjacent.end(),[&](int near) {
      return view.seat_at(near)==owner && (ranks[near]&(1u<<Mine));
    });
  }
  return result;
}

inline const char* flag_change(const Flags& old,const Flags& next,bool flag_removed) {
  if (old.min_hops==review_geometry::unreachable) return "none";
  if (flag_removed || next.min_hops<old.min_hops) return "progress";
  return next.min_hops>old.min_hops ? "regression" : "flat";
}

inline bool completed_flag_plan(const Observation& view,const Masks& ranks,const Flags& plan,const StepInfo& event) {
  for (int n=0;n<kNodes;++n) {
    if (plan.hops[n]==review_geometry::unreachable) continue;
    const int owner=view.seat_at(n);
    if (event.eliminated_mask&(1u<<owner)) return true;
    if (event.move.to==n && ranks[n]==(1u<<Flag) &&
        (event.outcome==Outcome::AttackerWins || event.outcome==Outcome::BothRemoved)) return true;
  }
  return false;
}

inline bool purposeless(const Observation& before,const Observation& after,Move move,const Rules& rules,
                        const Flags& old,const Flags& next) {
  using namespace review_geometry;
  if (before.seat_at(move.to)>=0 || old.hops!=next.hops) return false;
  const auto a=threats(before,rules), b=threats(after,rules);
  return a.enemy_targets==b.enemy_targets && a.friendly_flags.count()==b.friendly_flags.count() &&
         !opens_rail(before,after,move);
}

inline bool small_root(const Observation& view) {
  return std::count_if(std::begin(view.seats),std::end(view.seats),[](int seat){return seat>=0;})<=
         review_endgame::oracle_pieces;
}

inline std::optional<bool> exact_preserving(const State& root,Move move,const Rules& rules) {
  try {
    review_endgame::EndgameSolver solver(rules,{true,false,8192});
    auto after=root;
    step(after,move,rules);
    return solver.value(root)==solver.value(after);
  } catch (const review_endgame::Inconclusive&) {
    return {};
  } catch (const std::invalid_argument&) {
    return {};
  }
}

inline std::optional<bool> public_exact(const Observation& readable,const bool* public_out,
                                       Move chosen,const Rules& rules) {
  if (!small_root(readable)) return {};
  auto exact=visible_terminal_board(readable);
  if (!exact) return {};
  std::copy_n(public_out,kSeats,exact->out);
  return exact_preserving(*exact,chosen,rules);
}

inline uint64_t public_key(const Observation& view,const Masks& masks,const Rules& rules,Move chosen) {
  auto hash=rules_hash(rules,view.match);
  hash=fnv1a(view.seats,sizeof(view.seats),hash);
  hash=fnv1a(view.ranks,sizeof(view.ranks),hash);
  hash=fnv1a(masks.data(),masks.size()*sizeof(masks[0]),hash);
  const int context[]{view.turn,view.quiet_clock,chosen.from,chosen.to};
  return fnv1a(context,sizeof(context),hash);
}

struct Finding {
  uint64_t key=0;
  Ranking rank;
  std::optional<bool> public_preserved, truth_preserved;
  bool planning_error=false, uncertainty_cost=false, idle=false, oracle_eligible=false, public_singletons=false;
  MineLabel mine=MineLabel::None;
  const char* mine_attacker="none";
  const char* flag="none";
  Flags before{}, after{};
};

inline Finding finding(const State& before,const State& after,const StepInfo& event,const Rules& rules,
                       const OpeningMarks& old,const OpeningMarks& next,const OpeningMarks* policy,
                       const OpeningPrior& prior,Masks& available,Masks& used) {
  const auto move=event.move;
  const auto view=observe(before,event.seat);
  const auto after_view=observe(after,event.seat);
  available=rank_masks(view,&old);
  used=rank_masks(view,policy);
  const auto after_masks=rank_masks(after_view,&next);
  const auto proven=singleton_view(view,available);
  const auto proven_after=singleton_view(after_view,after_masks);
  Finding result;
  result.rank=rank_actions(view,rules,move,old,available,used,prior);
  result.oracle_eligible=small_root(view);
  result.public_singletons=result.oracle_eligible;
  for (int n=0;n<kNodes;++n) if (view.seat_at(n)>=0 && bit_count(available[n])!=1)
    result.public_singletons=false;
  if (result.public_singletons) result.public_preserved=public_exact(proven,before.out,move,rules);
  result.planning_error=result.public_preserved ? !*result.public_preserved : result.rank.human_error;
  result.key=public_key(view,available,rules,move);
  result.before=flag_plan(proven,available,rules);
  result.after=flag_plan(proven_after,after_masks,rules);
  result.flag=flag_change(result.before,result.after,completed_flag_plan(view,available,result.before,event));
  result.idle=purposeless(proven,proven_after,move,rules,result.before,result.after);
  result.uncertainty_cost=event.outcome!=Outcome::Move && !result.planning_error &&
                          flag_collision_value(event.outcome)<result.rank.human_expected;
  const bool mine=before.rank_at[move.to]==Mine;
  const int attacker=view.rank_at(move.from);
  result.mine=mine_label(mine,attacker,event.outcome,available[move.to],result.rank.legal,
                         result.rank.human_expected,result.planning_error,result.uncertainty_cost);
  if (mine) result.mine_attacker=attacker==Engineer ? "engineer" : attacker==Bomb ? "bomb" : "other";
  if (result.oracle_eligible)
    result.truth_preserved=result.public_preserved ? result.public_preserved : exact_preserving(before,move,rules);
  return result;
}

inline void write_bool(std::ostream& out,std::optional<bool> value) {
  out << (value ? (*value ? "true" : "false") : "null");
}

inline Json taxonomy_json(const Finding& f,const Masks& known,const Masks& used,int based_on,int actor) {
  std::ostringstream out;
  out << std::boolalpha << "{\"based_on_seq\":" << based_on << ",\"actor\":" << actor
      << ",\"position_key\":\"" << f.key << "\",\"m_known\":";
  array_json(out,known.data(),kNodes);
  out << ",\"m_used\":";
  array_json(out,used.data(),kNodes);
  out << ",\"gap_targets\":" << f.rank.gap_targets << ",\"extra_rank_bits\":" << f.rank.extra_bits
      << ",\"human_planning_error\":" << f.rank.human_error << ",\"stock_planning_error\":" << f.rank.stock_error
      << ",\"planning_error\":" << f.planning_error << ",\"uncertainty_cost\":" << f.uncertainty_cost
      << ",\"purposeless\":" << f.idle << ",\"mine_hit\":\"" << mine_name(f.mine)
      << "\",\"mine_attacker\":\"" << f.mine_attacker << "\",\"flag_plan\":\"" << f.flag
      << "\",\"roles_before\":" << f.before.roles << ",\"roles_after\":" << f.after.roles
      << ",\"mine_clear_routes_before\":" << f.before.clear_routes
      << ",\"mine_clear_routes_after\":" << f.after.clear_routes
      << ",\"oracle_eligible\":" << f.oracle_eligible << ",\"public_singletons\":" << f.public_singletons
      << ",\"public_value_preserving\":";
  write_bool(out,f.public_preserved);
  out << ",\"value_preserving\":";
  write_bool(out,f.truth_preserved);
  out << '}';
  return parse_json(out.str());
}

class ReviewHistory {
  PublicReplyHistory history_;
  OpeningMarks public_;
  const OpeningPrior& prior_;
public:
  ReviewHistory(const State& opening,const OpeningPrior& prior)
      : history_(opening,true,true),public_(public_support(opening,history_)),prior_(prior) {}

  Json advance(const State& before,const State& after,const StepInfo& event,const Rules& rules,
                  const OpeningMarks* consumed) {
    std::optional<bool> captured;
    const int defender=before.seat_at[event.move.to];
    if (rules.flag_eliminates && defender>=0 &&
        (event.outcome==Outcome::AttackerWins || event.outcome==Outcome::BothRemoved))
      captured=event.exit_reason[defender]==ExitReason::FlagRemoved;
    history_.advance(before,after,event,rules,captured);
    auto next=public_support(after,history_);
    Masks known,used;
    const auto result=finding(before,after,event,rules,public_,next,consumed,prior_,known,used);
    public_=std::move(next);
    return taxonomy_json(result,known,used,before.ply,event.seat);
  }
};
}
