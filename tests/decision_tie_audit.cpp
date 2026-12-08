// Research measurement, not a product entry point. Answers two questions about
// the shipped preference policies:
//   1. how often the integer score leaves the choice to the tie-break RNG, and
//   2. how much public rank evidence the policies throw away at unknown contacts.
// Referee truth is used only to advance the game and to check the public masks;
// every number reported here is computable from the acting seat's own view.
#include "../sim/decision.h"
#include "../sim/public_reply_history.h"
#include "../sim/opening_prior_file.h"
#include "../core/layout.h"
#include <fstream>
#include <iostream>
#include <sstream>
#include <vector>

using namespace jq;

namespace {

struct Totals {
  long long decisions = 0, legal = 0, ties = 0, levels = 0;
  long long all_tied = 0, tied_decisions = 0;
  long long contacts = 0, mask_bits = 0, determined = 0, determined_loss = 0;
  long long chosen_contacts = 0, chosen_determined = 0, chosen_determined_loss = 0;
  long long known_contacts = 0, ties_hiding_certain_loss = 0;
  long long games = 0, plies = 0;
  long long forced_certain_loss = 0;
};

int popcount(unsigned value) {
  int count = 0;
  for (; value; value &= value - 1) ++count;
  return count;
}

bool loses(unsigned outcomes) {
  return outcomes == (1u << static_cast<unsigned>(Outcome::DefenderWins));
}

std::pair<int,long long> measure_scores(const DecisionScorer& scorer,
                                      const std::vector<Move>& candidates, Totals& out) {
  std::vector<int> scores;
  scores.reserve(candidates.size());
  int best = 0;
  for (size_t i = 0; i < candidates.size(); ++i) {
    scores.push_back(scorer.score(candidates[i]).total());
    if (i == 0 || scores[i] > best) best = scores[i];
  }
  std::vector<int> distinct = scores;
  std::sort(distinct.begin(), distinct.end());
  distinct.erase(std::unique(distinct.begin(), distinct.end()), distinct.end());
  const long long tied = std::count(scores.begin(), scores.end(), best);
  out.ties += tied;
  out.levels += static_cast<long long>(distinct.size());
  out.tied_decisions += tied > 1;
  out.all_tied += tied == static_cast<long long>(candidates.size());
  return {best,tied};
}

// Contact counts use the full legal list. Ties use the list the scorer chooses from.
void measure_decision(const OpeningMarks& evidence, const DecisionScorer& scorer, Move chosen, Totals& out) {
  const auto& view=scorer.view;
  std::vector<Move> moves;
  gen_moves(view, view.viewer, moves);
  if (moves.empty()) return;
  std::vector<Move> candidates;
  const bool forced=scorer.candidates(candidates);
  out.forced_certain_loss+=forced;
  ++out.decisions;
  out.legal += static_cast<long long>(moves.size());
  const auto [best,tied]=measure_scores(scorer,candidates,out);
  bool top_tie_hides_loss = false;
  for (const auto move:moves) {
    const int owner = view.seat_at(move.to);
    if (owner < 0 || view.team(owner) == view.team(view.viewer)) continue;
    if (view.rank_at(move.to) != Unknown) {
      ++out.known_contacts;
      continue;
    }
    const unsigned mask = scorer.evidence ? compatible_rank_mask(view,evidence,move.to) : evidence.ranks[move.to];
    const unsigned outcomes = collision_outcome_mask(view.rank_at(move.from), mask, scorer.rules);
    const bool unique = outcomes != 0 && (outcomes & (outcomes - 1)) == 0;
    ++out.contacts;
    out.mask_bits += popcount(mask);
    out.determined += unique;
    out.determined_loss += loses(outcomes);
    // A provable suicide that the score function rates as good as the best move:
    // the tie-break RNG, not the evaluation, decides whether it is played.
    if (loses(outcomes) && tied > 1 && std::find(candidates.begin(),candidates.end(),move)!=candidates.end() &&
        scorer.score(move).total()==best) top_tie_hides_loss = true;
    if (!(move == chosen)) continue;
    ++out.chosen_contacts;
    out.chosen_determined += unique;
    out.chosen_determined_loss += loses(outcomes) && !forced;
  }
  out.ties_hiding_certain_loss += top_tie_hides_loss;
}

void verify_masks(const State& referee, const Observation& view, const OpeningMarks& evidence) {
  for (int n=0;n<kNodes;++n)
    if (view.seat_at(n)>=0 && view.rank_at(n)==Unknown)
      expect_value(compatible_rank_mask(view,evidence,n)&(1u<<referee.rank_at[n]),
                   "public mask excluded the actual hidden rank");
}

void play(uint64_t seed,const Rules& rules,SimulationPolicy mode,const OpeningPrior* prior,Totals& out) {
  Rng layout_rng(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  for (int seat = 0; seat < kSeats; ++seat) generate_layout(layouts[seat], layout_rng);
  int first = rules.random_first_seat ? static_cast<int>(layout_rng.below(kSeats)) : 0;
  State state;
  init_state(state, layouts, first, rules, MatchKind::FourSeats);
  Rng policy_rng(mix_seed(seed, 1));
  DecisionHistory history(state,mode,rules);
  while (state.result == Result::Ongoing) {
    const auto view = observe(state, state.to_move);
    // The shared public tracker only. Folding in the actor's private identities
    // could only narrow enemy masks further, so this is a lower bound on the
    // evidence the acting seat already holds.
    const auto& evidence = history.marks();
    const auto scorer=game_scorer(view,rules,mode,&history,prior);
    if (scorer.evidence) verify_masks(state,view,evidence);
    Move move;
    if (!scorer.choose(policy_rng, move) || !is_legal(state, move)) throw std::runtime_error("no valid action");
    measure_decision(evidence, scorer, move, out);
    const State before = state;
    const auto event = step(state, move, rules);
    history.advance(before, state, event, rules);
  }
  ++out.games;
  out.plies += state.ply;
}

double ratio(long long a, long long b) { return b ? static_cast<double>(a) / static_cast<double>(b) : 0.0; }

void report(const std::string& policy, const Totals& t) {
  std::cout << "{\"policy\":\"" << policy << "\",\"games\":" << t.games
            << ",\"plies\":" << t.plies << ",\"decisions\":" << t.decisions
            << ",\"mean_legal\":" << ratio(t.legal, t.decisions)
            << ",\"mean_top_tie\":" << ratio(t.ties, t.decisions)
            << ",\"mean_score_levels\":" << ratio(t.levels, t.decisions)
            << ",\"share_decisions_with_tie\":" << ratio(t.tied_decisions, t.decisions)
            << ",\"share_decisions_fully_tied\":" << ratio(t.all_tied, t.decisions)
            << ",\"share_ties_hiding_certain_loss\":" << ratio(t.ties_hiding_certain_loss, t.decisions)
            << ",\"known_enemy_contact_options\":" << t.known_contacts
            << ",\"unknown_contact_options\":" << t.contacts
            << ",\"mean_compatible_ranks\":" << ratio(t.mask_bits, t.contacts)
            << ",\"share_contacts_outcome_determined\":" << ratio(t.determined, t.contacts)
            << ",\"share_contacts_certain_loss\":" << ratio(t.determined_loss, t.contacts)
            << ",\"chosen_unknown_contacts\":" << t.chosen_contacts
            << ",\"share_chosen_contacts_determined\":" << ratio(t.chosen_determined, t.chosen_contacts)
            << ",\"share_chosen_contacts_certain_loss\":"
            << ratio(t.chosen_determined_loss, t.chosen_contacts-t.forced_certain_loss)
            << ",\"certain_loss_moves_per_decision\":" << ratio(t.chosen_determined_loss, t.decisions);
  if (simulation_policy(policy).flag_route_evidence) std::cout << ",\"forced_certain_loss\":" << t.forced_certain_loss;
  std::cout << "}\n";
}

}  // namespace

int main(int argc, char** argv) {
  try {
    if (argc!=4 && argc!=5) throw std::runtime_error("usage: decision_tie_audit RULES POLICY GAMES [PRIOR]");
    Rules rules;
    std::string error;
    if (!parse_rules(read_text(argv[1]), rules, error)) throw std::runtime_error(error);
    const std::string policy = argv[2];
    const auto mode = simulation_policy(policy);
    const auto prior=load_opening_prior(argc==5 ? argv[4] : nullptr);
    const int games = std::stoi(argv[3]);
    if (games <= 0 || games > 4096) throw std::runtime_error("game count out of range");
    Totals totals;
    for (int i = 0; i < games; ++i)
      play(static_cast<uint64_t>(900000+i),rules,mode,prior ? &prior->weights : nullptr,totals);
    report(policy, totals);
    return 0;
  } catch (const std::exception& error) {
    std::cerr << "ERROR: " << error.what() << '\n';
    return 1;
  }
}
