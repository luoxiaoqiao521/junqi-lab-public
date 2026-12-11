#pragma once
#include "immediate_win.h"
#include "log.h"
#include "private_session.h"
#include "public_reply_history.h"
#include "search_player.h"
#include "rollout_teacher.h"
#include "tactical_search.h"
#include "visible_terminal.h"
#include "../strategy/flag_objective.h"
#include <chrono>
#include <optional>
namespace jq {
enum class DecisionKind { Random, Heuristic, FlagRoute, CollisionHeuristic, TerminalHeuristic, FlagRouteEvidence, Private };
enum class TacticalProof { Disabled, Enabled };

struct TacticalProofTrace {
  tactical::Analysis analysis;
  int64_t ns=0;
};

struct SimulationPolicy {
  int heuristic_seats=0;
  bool flag_route=false;
  int heuristic_version=1;
  bool flag_route_evidence=false;
  bool human_prior=false;
  bool veto=true;
  bool certified_flag=false;
  bool live_belief=false;
  const SearchPlayerConfig* search=nullptr;
  const RolloutConfig* rollout=nullptr;
  DecisionKind private_kind=DecisionKind::Random;
  TacticalProof proof=TacticalProof::Disabled;
  bool records_decision() const { return flag_route || flag_route_evidence || heuristic_seats; }
  DecisionKind at(int seat) const {
    if (private_kind==DecisionKind::Private) return private_kind;
    if (flag_route_evidence) return DecisionKind::FlagRouteEvidence;
    if (flag_route) return DecisionKind::FlagRoute;
    if (!(heuristic_seats&(1<<seat))) return DecisionKind::Random;
    if (heuristic_version==3) return DecisionKind::TerminalHeuristic;
    return heuristic_version==2 ? DecisionKind::CollisionHeuristic : DecisionKind::Heuristic;
  }
};

inline bool is_proof_policy(std::string_view policy) { return policy == "v3-native-proof"; }
inline SimulationPolicy simulation_policy(const std::string& policy,const RolloutConfig* rollout=nullptr) {
  if (policy == "random") return {};
  if (policy == private_policy_name || is_proof_policy(policy)) {
    SimulationPolicy mode;
    mode.private_kind=DecisionKind::Private;
    return mode;
  }
  if (policy == "flag-route") return {0,true};
  if (policy == "flag-route-evidence" || policy=="A10") return {0,false,1,true,true,true};
  if (policy == "flag-route-certified") return {0,false,1,true,true,true,true};
  if (policy == "flag-route-belief") return {0,false,1,true,true,true,true,true};
  if (policy == "flag-route-belief-proof") {
    auto mode=simulation_policy("flag-route-belief");
    mode.proof=TacticalProof::Enabled;
    return mode;
  }
  if (policy == "rt-flag-route-belief") {
    expect_value(rollout,"rt-flag-route-belief requires a rollout config");
    return {0,false,1,true,true,true,true,true,nullptr,rollout};
  }
  if (policy == "flag-route-search") return {0,false,1,true,true,true,true,true,&search_configuration()};
  if (policy == "A00") return {0,false,1,true,false,true};
  if (policy == "A01") return {0,false,1,true,false,false};
  if (policy == "A11") return {0,false,1,true,true,false};
  const int version=policy.rfind("heuristic-3-",0)==0?3:policy.rfind("heuristic-2-",0)==0?2:1;
  const auto name=version>1?"heuristic-"+policy.substr(12):policy;
  if (name == "heuristic-ns") return {5,false,version};
  if (name == "heuristic-ew") return {10,false,version};
  if (name == "heuristic-all") return {15,false,version};
  if (name == "heuristic-south") return {1,false,version};
  if (name == "heuristic-east") return {2,false,version};
  throw std::runtime_error("unsupported policy");
}

struct DecisionHistory : PublicReplyHistory {
  std::optional<PublicReplyHistory> terminal;
  std::optional<BehaviourHistory> behaviour;
  bool live;

  DecisionHistory(const State& opening,SimulationPolicy policy,const Rules& rules)
      : PublicReplyHistory(opening,true,policy.live_belief),live(policy.live_belief) {
    if (live) refine_live_opening();
    if (live && (policy.rollout || !search_config_path().empty())) behaviour.emplace();
    if (policy.certified_flag && opening.match==MatchKind::FourSeats && rules.eliminate_exhausted_movers &&
        rules.flag_eliminates && !rules.draw_before_win)
      terminal.emplace(opening,true,true);
  }

  void advance(const State& before,const State& after,const StepInfo& event,const Rules& rules) {
    if (live) advance_live(before,after,event,rules);
    else PublicReplyHistory::advance(before,after,event,rules);
    if (terminal) terminal->advance_settlement(before,after,event,rules);
    if (behaviour) behaviour->advance(event.move,event.outcome,observe(after,kNone));
  }
};

inline std::optional<DecisionHistory> decision_history(const State& opening, SimulationPolicy policy,const Rules& rules) {
  if (policy.flag_route_evidence) return DecisionHistory(opening,policy,rules);
  return std::nullopt;
}

inline int certify_terminal_flag(const Observation& view,const PublicReplyHistory& history,const Rules& rules) {
  const unsigned enemies=occupied_enemies(view);
  if (!enemies || (enemies&(enemies-1))) return kNone;
  std::vector<Move> moves;
  gen_moves(view,view.viewer,moves);
  const auto potential=[&](Move move) {
    return view.rank_at(move.to)==Unknown && Board::get().node(move.to).kind==NodeKind::HQ &&
           public_terminal_flag(view,move,rules,enemies,true) &&
           (compatible_rank_mask(view,history.marks(),move.to)&(1u<<Flag));
  };
  if (std::none_of(moves.begin(),moves.end(),potential)) return kNone;
  const auto proven=history.public_support(view);
  for (const auto move:moves)
    if (potential(move) && compatible_rank_mask(view,proven,move.to)==(1u<<Flag)) return move.to;
  return kNone;
}

struct DecisionScorer {
  const Observation& view;
  const Rules& rules;
  DecisionKind kind;
  std::optional<FlagObjective> objective;
  std::optional<State> visible_board;
  const OpeningMarks* evidence;
  const OpeningPrior* prior=nullptr;
  bool veto=true;
  int certified_flag=kNone;
  SearchPlayerHook search;
  RolloutTeacherHook rollout;
  const DecisionHistory* rollout_history=nullptr;
  bool full_proof=false;
  TacticalProofTrace* proof_trace=nullptr;
  DecisionScorer(const Observation& o, const Rules& r, DecisionKind type, const OpeningMarks* marks=nullptr)
      : view(o),rules(r),kind(type),evidence(type==DecisionKind::FlagRouteEvidence ? marks : nullptr) {
    expect_value(kind!=DecisionKind::FlagRouteEvidence || evidence,"evidence policy requires a public history");
    if (kind==DecisionKind::FlagRoute || evidence) objective.emplace(view);
    if (kind==DecisionKind::TerminalHeuristic && rules.flag_eliminates)
      visible_board=visible_terminal_board(view);
  }
  DecisionScorer(const Observation& o,const Rules& r,SimulationPolicy mode,const OpeningMarks* marks,
                 const OpeningPrior* opening_prior=nullptr,const PublicReplyHistory* terminal=nullptr,
                 IdentityVisibility visibility=IdentityVisibility::OwnAndPublic)
      : DecisionScorer(o,r,mode.at(o.turn),marks) {
    prior=mode.human_prior ? opening_prior : nullptr;
    veto=mode.veto;
    full_proof=mode.proof==TacticalProof::Enabled && visibility==IdentityVisibility::AllIdentities;
    if (mode.certified_flag && terminal) certified_flag=certify_terminal_flag(view,*terminal,rules);
  }
  MoveScore score(Move m) const {
    if (objective) return objective->score(view,m,rules,evidence,prior,certified_flag);
    if (kind==DecisionKind::Random) return {};
    if (const auto result=visible_result(visible_board,m,rules)) {
      if (*result==Result::Team0Wins || *result==Result::Team1Wins) {
        const int winner=*result==Result::Team0Wins?0:1;
        return {winner==team_of(view.turn,view.match)?20000:-20000,0,0};
      }
    }
    const bool corrected=kind==DecisionKind::CollisionHeuristic || kind==DecisionKind::TerminalHeuristic;
    if (corrected && view.rank_at(m.to)==Flag &&
        public_terminal_flag(view,m,rules,occupied_enemies(view)))
      return {10000,0,0};
    return score_move(view,m,corrected?&rules:nullptr);
  }
  bool candidates(std::vector<Move>& moves) const {
    gen_moves(view,view.viewer,moves);
    if (!veto || !evidence || moves.empty()) return false;
    const auto rejected=[&](Move move){return certain_contact_loss(view,move,rules,*evidence);};
    if (std::all_of(moves.begin(),moves.end(),rejected)) return true;
    moves.erase(std::remove_if(moves.begin(),moves.end(),rejected),moves.end());
    return false;
  }
  bool choose(Rng& rng, Move& selected) const;
};

inline DecisionScorer game_scorer(const Observation& view,const Rules& rules,SimulationPolicy policy,
                                 const DecisionHistory* history,const OpeningPrior* prior=nullptr,
                                 IdentityVisibility visibility=IdentityVisibility::OwnAndPublic) {
  DecisionScorer scorer(view,rules,policy,history ? &history->marks() : nullptr,prior,
                        history && history->terminal ? &*history->terminal : nullptr,visibility);
  if (policy.search) scorer.search={policy.search,history,history && history->behaviour ? &*history->behaviour : nullptr};
  if (policy.rollout) {
    scorer.rollout.config=policy.rollout;
    scorer.rollout_history=history;
  }
  return scorer;
}

inline bool DecisionScorer::choose(Rng& rng,Move& selected) const {
  if (kind==DecisionKind::Private) throw std::runtime_error("private policy requires a seat session");
  if (kind==DecisionKind::Random) return random_move(view,rng,selected);  // rule-validation player stays uniform
  if (const auto win=provable_team_win(view,rules,evidence)) { selected=*win; return true; }
  if (view.viewer!=view.turn) return false;
  if (full_proof) {
    const auto board=visible_terminal_board(view);
    // Without immediate retirement, an empty seat can still be in the game.
    if (board && (rules.flag_eliminates || rules.check_involved_no_move ||
                  std::none_of(std::begin(board->out),std::end(board->out),[](bool out){return out;}))) {
      const auto start=proof_trace ? std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point{};
      const auto answer=tactical::analyze(*board,rules,{5,250000});
      if (proof_trace) {
        proof_trace->ns=std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::steady_clock::now()-start).count();
        proof_trace->analysis=answer;
      }
      const int win=view.team(view.turn)==0 ? 1 : -1;
      // analyze sets a winning value only after its independent reply check.
      if (answer.value==win && answer.move && answer.proof_nodes) { selected=*answer.move; return true; }
    }
  }
  std::vector<Move> moves;
  candidates(moves);
  retain_best_risk(view,rules,moves);
  if (rollout.config) {
    expect_value(rollout_history,"rollout teacher requires public history");
    const auto student=simulation_policy("flag-route-belief");
    const auto next=[&](const Observation& observed,const DecisionHistory& history,Rng& keyed,Move& move) {
      return game_scorer(observed,rules,student,&history,prior).choose(keyed,move);
    };
    if (rollout.select(view,rules,prior,*rollout_history,moves,rng,selected,next,
                       [&](Move m){return score(m).total();})) return true;
  }
  if (search.select(view,rules,prior,moves,rng,selected,[&](Move m){return score(m).total();})) return true;
  return preferred_move(moves,rng,selected,[&](Move m){return score(m).total();});
}

inline Json decision_record(const DecisionScorer& scorer, Move m) {
  const auto& o=scorer.view;
  const auto score=scorer.score(m);
  const char* name=scorer.kind==DecisionKind::FlagRouteEvidence ? "flag-route-evidence" :
      scorer.objective ? "flag-route-1" :
      scorer.kind==DecisionKind::TerminalHeuristic ? "heuristic-3" :
      scorer.kind==DecisionKind::CollisionHeuristic ? "heuristic-2" :
      scorer.kind==DecisionKind::Heuristic ? "heuristic-1" : "random-1";
  std::ostringstream out;
  out << "{\"policy\":\"" << name
      << "\",\"viewer\":" << o.viewer << ",\"based_on_seq\":" << o.ply
      << ",\"objective\":" << score.objective << ",\"position\":" << score.position
      << ",\"exposure\":" << score.exposure << ",\"total\":" << score.total() << '}';
  return parse_json(out.str());
}
inline std::string decision_frame(const State& state, const StepInfo& event, const Json& decision,
                                  IdentityVisibility visibility, bool settlement = false, bool review = false) {
  auto frame = parse_json(frame_json(state,&event,visibility,settlement,review));
  frame.object["decision"] = decision;
  return dump_json(frame);
}
}
