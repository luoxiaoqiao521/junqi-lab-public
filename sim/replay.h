#pragma once
#include "config.h"
#include "log.h"
#include "decision.h"
#include "opening_prior_file.h"
#include "review_taxonomy.h"
#include "../belief/contacts.h"
#include "../core/expect.h"
#include "../core/layout.h"
#include <iostream>
#include <functional>
#include <optional>
namespace jq {
inline State replay_initial(const Json& h, Rules& rules, IdentityVisibility* recorded_visibility=nullptr) {
  expect_value(!h.object.count("learned_policy_hash"), "retired learned policy log is unsupported");
  expect_value(h.at("type").str() == "header" && h.at("schema").integer() == 1, "log schema");
  expect_value(h.at("engine").str() == "junqi-mvp-1" && h.at("topology").str() == "experimental-129-v1", "engine/topology version mismatch");
  expect_value(h.at("history_complete").boolean() && h.at("info_level").str() == "referee_private", "incomplete/non-private log");
  std::string err, rt = dump_json(h.at("rules")), ot = dump_json(h.at("observation"));
  if (!parse_rules(rt, rules, err)) throw std::runtime_error(err);
  const auto visibility=validate_observation(ot,rules);
  const auto match = h.object.count("match") ? MatchKind::SouthNorth : MatchKind::FourSeats;
  if (match == MatchKind::SouthNorth) {
    expect_value(h.at("match").str()=="single-dark", "unsupported match");
    const auto& config=h.at("rules");
    expect_value(config.at("players").integer()==2 && dump_json(config.at("teams"))=="[[0],[2]]",
                 "single match metadata mismatch");
    expect_value(visibility==IdentityVisibility::OwnAndPublic,"single-dark requires hidden opponent ranks");
  }
  if (recorded_visibility) *recorded_visibility=visibility;
  else expect_value(visibility==IdentityVisibility::OwnAndPublic,"diagnostic requires four-dark visibility");
  expect_value(h.at("rules_hash").str() == std::to_string(rules_hash(rules,match)), "rules hash mismatch");
  expect_value(h.at("observation_hash").str() == std::to_string(fnv1a(ot.data(), ot.size())), "observation hash mismatch");
  const auto& ls = h.at("layouts"); int8_t layouts[kSeats][kPiecesPerSeat]{};
  expect_value(ls.type == 'a' && ls.array.size() == 4, "layout count");
  for (int s = 0; s < 4; ++s) {
    const bool active=participates(match,s);
    expect_value(ls.array[s].type == 'a' && ls.array[s].array.size() == (active ? size_t(kPiecesPerSeat) : 0),
                 "layout slots for match");
    if (!active) continue;
    for (int k = 0; k < 25; ++k) {
      int rank = ls.array[s].array[k].integer(); expect_value(rank >= Flag && rank < RankCount, "rank bounds");
      layouts[s][k] = static_cast<int8_t>(rank);
    }
    expect_value(valid_layout(layouts[s]), "invalid deployment");
  }
  int first = h.at("first").integer(); expect_value(participates(match,first), "invalid first seat for match");
  std::ostringstream board; board << '{'; board_json(board); board << '}'; auto expected = parse_json(board.str());
  for (const auto& kv : expected.object) expect_value(dump_json(h.at(kv.first)) == dump_json(kv.second), "board data mismatch");
  State s; init_state(s, layouts, first, rules, match); return s;
}
// Diagnostic only: inspect reachable enemy squares, not their hidden ranks.
inline void report_candidates(const DecisionScorer& scorer, Move chosen) {
  const auto& observation=scorer.view;
  const bool scored=scorer.kind!=DecisionKind::Random;
  std::vector<Move> moves;
  scorer.candidates(moves);
  const int chosen_score = scorer.score(chosen).total();
  int attack_count = 0, best_attack = -100000, same_score_alternatives = 0;
  for (const auto move : moves) {
    const int score = scorer.score(move).total();
    if ((move.from != chosen.from || move.to != chosen.to) && score == chosen_score)
      ++same_score_alternatives;
    if (observation.seat_at(move.to) >= 0 &&
        observation.team(observation.seat_at(move.to)) != observation.team(observation.viewer)) {
      ++attack_count;
      best_attack = std::max(best_attack, score);
    }
  }
  std::cout << "CAND " << observation.ply + 1 << ' ' << moves.size() << ' ' << attack_count
            << ' ' << (attack_count && scored ? chosen_score - best_attack : 0)
            << ' ' << (scored ? same_score_alternatives : 0) << '\n';
}
inline StepInfo step_with_public_ranks(State& state, const Rules& rules, int viewer,
                                  Move action, OpeningMarks* marks) {
  if (!marks) return step(state,action,rules);
  const auto before=observe(state,viewer);
  const auto event=step(state,action,rules);
  advance_public_ranks(*marks,before,observe(state,viewer),action,event.outcome);
  return event;
}
inline StepInfo replay_frame(const Json& frame, const Rules& rules, State& s, State& undo,
                             IdentityVisibility visibility, SimulationPolicy policy, bool candidates, bool settlement,
                             bool review = false,DecisionHistory* history=nullptr,const OpeningPrior* prior=nullptr) {
  const auto& ev=frame.at("event");
  expect_value(ev.type=='a' && ev.array.size()==6,"event shape");
  const int from=ev.array[1].integer(), to=ev.array[2].integer();
  expect_value(from>=0 && from<kNodes && to>=0 && to<kNodes,"move bounds");
  const Move move{uint8_t(from),uint8_t(to)};
  const auto observation=observe(s,s.to_move,visibility);
  expect_value(!history || (!history->terminal && !history->live) || settlement,
               "public evidence requires public settlement details");
  const auto scorer=game_scorer(observation,rules,policy,history,prior);
  if (candidates && policy.private_kind!=DecisionKind::Private) report_candidates(scorer,move);
  StepInfo info;
  expect_value(apply_checked(s,move,rules,undo,info),"illegal replay move");
  const auto expected=policy.records_decision() ? decision_frame(s,info,decision_record(scorer,move),visibility,settlement,review)
                           : frame_json(s,&info,visibility,settlement,review);
  expect_value(dump_json(frame)==dump_json(parse_json(expected)),"frame/event mismatch");
  if (history) history->advance(undo,s,info,rules);
  return info;
}

struct ReplayEvidenceDiagnostics {
  int evidence_seat;
  int route_checks = 0, engineer_only = 0, collision_checks = 0, narrowed = 0;
  int marked_contacts = 0, bomb_outcome_changes = 0, evidence_turns = 0;
  int survivor_attack_turns = 0;
  SurvivorEvidence survivor;
  OpeningMarks opening_marks;

  ReplayEvidenceDiagnostics(const State& opening,int seat)
      : evidence_seat(seat),opening_marks(observe(opening,seat),true) {}

  void advance(const State& undo,const StepInfo& info,const State& s,const Rules& rules) {
    const auto move=info.move;
    const auto visible = observe(undo, evidence_seat);
    unsigned route = all_evidence_ranks;
    if (info.seat == evidence_seat) {
      const auto contacts = opening_contacts(visible,opening_marks,rules);
      ++evidence_turns;
      survivor_attack_turns += survivor_changes_attack(visible,survivor,rules);
      marked_contacts += contacts.marked;
      bomb_outcome_changes += contacts.bomb_changes_outcome;
    }
    if (visible.rank_at(move.from) == Unknown) {
      const auto ranks = public_route_ranks(visible, move);
      route = ranks;
      expect_value(ranks != 0, "public route inconsistent with rules");
      ++route_checks;
      engineer_only += ranks == (1u << Engineer);
    } else if (info.seat == evidence_seat && info.outcome != Outcome::Move &&
               visible.rank_at(move.to) == Unknown) {
      const auto ranks = public_defender_ranks(visible.rank_at(move.from), info.outcome, rules);
      expect_value(ranks != 0, "public collision inconsistent with rules");
      ++collision_checks;
      narrowed += ranks != all_evidence_ranks;
    }
    const auto after = observe(s,evidence_seat);
    survivor.advance(visible,after,move,info.outcome,opening_marks,route,rules);
    opening_marks.advance(move,info.outcome,after,route);
  }

  void report() const {
    std::cout << "PUBLIC EVIDENCE routes=" << route_checks << " engineer_only=" << engineer_only
              << " collisions=" << collision_checks << " narrowed=" << narrowed
              << " opening_no_bomb_contact_turns=" << marked_contacts
              << " bomb_outcome_change_turns=" << bomb_outcome_changes
              << " evidence_turns=" << evidence_turns
              << " survivor_attack_turns=" << survivor_attack_turns
              << " survivor_encounters=" << survivor.encounters << " survivor_moves=" << survivor.first_moves << '\n';
  }
};

using ReplayObserver = std::function<void(const State&, const StepInfo&, const State&)>;

inline bool setup_review_taxonomy(Json& header,const State& state,IdentityVisibility visibility,
                                  SimulationPolicy policy,const LoadedOpeningPrior* prior,bool output) {
  const bool tagged=header.object.count("review_taxonomy_prior_hash")!=0;
  const bool eligible=state.match==MatchKind::FourSeats && visibility==IdentityVisibility::OwnAndPublic &&
                      (policy.flag_route || policy.flag_route_evidence);
  if (tagged)
    expect_value(eligible && prior && header.object.count("review_version") &&
                 header.at("review_taxonomy_prior_hash").str()==prior->fingerprint,
                 "taxonomy review requires its matching analysis prior");
  if (output && eligible && prior) header.object["review_taxonomy_prior_hash"]=parse_json(quote_json(prior->fingerprint));
  return tagged;
}

inline void write_review_frame(std::ostream& out,const State& state,const StepInfo& info,const Json& frame,
                                IdentityVisibility visibility,SimulationPolicy policy,bool settlement,
                                const std::optional<Json>& taxonomy) {
  const auto body=policy.records_decision() ? decision_frame(state,info,frame.at("decision"),visibility,settlement,true)
                                          : frame_json(state,&info,visibility,settlement,true);
  if (!taxonomy) {
    out << body << '\n';
    return;
  }
  auto extended=parse_json(body);
  extended.object["review_taxonomy"]=*taxonomy;
  out << dump_json(extended) << '\n';
}

inline void replay(const std::string& file, bool candidates = false,
                   const ReplayObserver& observer = {}, int evidence_seat = -1,
                   std::ostream* review_output=nullptr,const LoadedOpeningPrior* supplied_prior=nullptr) {
  std::string text = read_text(file); expect_value(!text.empty() && text.back() == '\n', "truncated log tail");
  std::istringstream input(text); std::string line; std::getline(input, line);
  auto header = parse_json(line);
  expect_value(!header.object.count("source_tape"),"recorded JGS review requires the archival replay entry");
  const auto policy=header.object.count("policy")?simulation_policy(header.at("policy").str()):SimulationPolicy{};
  const auto prior=replay_opening_prior(header,supplied_prior);
  Rules rules; IdentityVisibility visibility;
  State s = replay_initial(header,rules,&visibility);
  auto history=decision_history(s,policy,rules);
  const bool settlement=header.object.count("settlement_detail")!=0;
  const bool review=header.object.count("review_version")!=0;
  const bool tagged=setup_review_taxonomy(header,s,visibility,policy,supplied_prior,review_output!=nullptr);
  std::optional<review_taxonomy::ReviewHistory> audit;
  if (header.object.count("review_taxonomy_prior_hash")) audit.emplace(s,supplied_prior->weights);
  if (review) expect_value(header.at("review_version").integer()==1,"unsupported review version");
  if (settlement) expect_value(header.at("settlement_detail").boolean() && (rules.eliminate_exhausted_movers || policy.live_belief),
                               "invalid settlement detail profile");
  if (s.match==MatchKind::SouthNorth || visibility!=IdentityVisibility::OwnAndPublic)
    expect_value(!observer && evidence_seat<0, "diagnostic requires a four-dark match");
  expect_value(bool(std::getline(input, line)), "missing initial frame");
  expect_value(dump_json(parse_json(line)) == dump_json(parse_json(frame_json(s,nullptr,visibility,false,review))), "initial frame mismatch");
  if (review_output) {
    header.object["review_version"]=parse_json("1");
    *review_output << dump_json(header) << '\n' << frame_json(s,nullptr,visibility,false,true) << '\n';
  }
  std::optional<ReplayEvidenceDiagnostics> diagnostics;
  if (evidence_seat >= 0) diagnostics.emplace(s,evidence_seat);
  while (std::getline(input, line)) {
    expect_value(!line.empty() && s.result == Result::Ongoing, "extra/empty event");
    State undo;
    auto frame=parse_json(line);
    const auto embedded=frame.object.extract("review_taxonomy");
    expect_value(tagged==!embedded.empty(),"missing or unexpected review taxonomy");
    std::optional<OpeningMarks> consumed;
    if (audit && history) consumed=history->marks();
    const auto info=replay_frame(frame,rules,s,undo,visibility,policy,candidates,settlement,review,
                                 history ? &*history : nullptr,prior);
    std::optional<Json> taxonomy;
    if (audit) taxonomy=audit->advance(undo,s,info,rules,consumed ? &*consumed : nullptr);
    if (tagged) expect_value(dump_json(embedded.mapped())==dump_json(*taxonomy),"review taxonomy mismatch");
    if (review_output) write_review_frame(*review_output,s,info,frame,visibility,policy,settlement,taxonomy);
    if (diagnostics) diagnostics->advance(undo,info,s,rules);
    if (observer) observer(undo,info,s);
  }
  expect_value(s.result != Result::Ongoing, "unfinished log");
  if (diagnostics) diagnostics->report();
  std::cout << "REPLAY PASS plies=" << s.ply << " result=" << int(s.result) << '\n';
}
}
