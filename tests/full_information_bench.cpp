#include "../sim/review_geometry.h"
#include "../sim/config.h"
#include "../sim/decision.h"
#include "../core/layout.h"
#include <iomanip>
#include <iostream>

namespace c5 {
using namespace jq;
using namespace jq::review_geometry;
struct Example {
  uint64_t seed=0;
  int ply=0, seat=0;
  Move move;
  int before=0, after=0;
};

struct Totals {
  int games=0, decisions=0, truncated=0, known_scores=0, known_selected=0;
  int mines=0, forced_mines=0, losses=0, forced_losses=0;
  std::array<int,3> mine_attackers{};
  int flag_plans=0, regressions=0, purposeless=0, shuffles=0;
  Example mine, loss, regression, idle, shuffle;
};

using Recent = std::array<std::array<int,kNodes>,kPieces>;

bool collision_scored(const DecisionScorer& scorer, Move move) {
  const auto& v=scorer.view;
  if (v.seat_at(move.to)<0 || v.rank_at(move.to)==Unknown) return false;
  const bool corrected=scorer.kind==DecisionKind::CollisionHeuristic || scorer.kind==DecisionKind::TerminalHeuristic;
  if (!scorer.objective && !corrected) return false;
  if (public_terminal_flag(v,move,scorer.rules,occupied_enemies(v))) return false;
  if (const auto result=visible_result(scorer.visible_board,move,scorer.rules))
    if (*result==Result::Team0Wins || *result==Result::Team1Wins) return false;
  return true;
}

bool choose(const DecisionScorer& scorer,Rng& rng,Move& selected,Totals& out) {
  if (scorer.kind==DecisionKind::Random) return scorer.choose(rng,selected);
  std::vector<Move> candidates;
  scorer.candidates(candidates);
  return preferred_move(candidates,rng,selected,[&](Move move) {
    const int score=scorer.score(move).total();
    out.known_scores+=collision_scored(scorer,move);
    return score;
  });
}

void first(Example& record,Example example) {
  if (record.seed==0) record=example;
}

void contacts(const Observation& view,Move move,bool forced,const Rules& rules,Totals& out,Example example) {
  const int target=view.rank_at(move.to), attacker=view.rank_at(move.from);
  if (view.seat_at(move.to)<0 || target==Unknown) return;
  ++out.known_selected;
  if (target==Mine) {
    ++out.mine_attackers[attacker==Engineer ? 0 : attacker==Bomb ? 1 : 2];
    if (attacker!=Engineer) {
      ++out.mines;
      out.forced_mines+=forced;
      if (!forced) first(out.mine,example);
    }
  }
  if (resolve(attacker,target,rules)==Outcome::DefenderWins) {
    ++out.losses;
    out.forced_losses+=forced;
    if (!forced) first(out.loss,example);
  }
}

void plans(const Observation& before,const Observation& after,Move move,const Rules& rules,Totals& out,Example example) {
  const auto old=flag_distances(before,rules);
  auto next=flag_distances(after,rules);
  keep_captured_flags(before,after,next);
  const int a=*std::min_element(old.begin(),old.end()), b=*std::min_element(next.begin(),next.end());
  if (a<unreachable) {
    ++out.flag_plans;
    if (b>a) {
      ++out.regressions;
      example.before=a;
      example.after=b;
      first(out.regression,example);
    }
  }
  if (before.seat_at(move.to)>=0 || old!=next) return;
  const auto old_threat=threats(before,rules), new_threat=threats(after,rules);
  if (old_threat.enemy_targets==new_threat.enemy_targets &&
      old_threat.friendly_flags.count()==new_threat.friendly_flags.count() &&
      !opens_rail(before,after,move)) {
    ++out.purposeless;
    first(out.idle,example);
  }
}

void play(uint64_t seed,const Rules& rules,IdentityVisibility visibility,SimulationPolicy mode,Totals& out) {
  Rng layout_rng(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  for (auto& layout : layouts) generate_layout(layout,layout_rng);
  const int start=rules.random_first_seat ? static_cast<int>(layout_rng.below(kSeats)) : 0;
  State state;
  init_state(state,layouts,start,rules,MatchKind::FourSeats);
  auto history=decision_history(state,mode,rules);
  Rng rng(mix_seed(seed,1));
  Recent recent;
  for (auto& piece : recent) piece.fill(-7);
  std::vector<Move> legal;
  while (state.result==Result::Ongoing) {
    const int actor=state.to_move;
    const auto view=observe(state,actor,visibility);
    const auto scorer=game_scorer(view,rules,mode,history ? &*history : nullptr);
    Move move;
    legal_moves(state,legal);
    expect_value(choose(scorer,rng,move,out) && std::find(legal.begin(),legal.end(),move)!=legal.end(),
                 "diagnostic policy did not select a legal move");
    const Example example{seed,state.ply,actor,move};
    ++out.decisions;
    contacts(view,move,legal.size()==1,rules,out,example);
    auto& positions=recent[state.id_at[move.from]];
    if (state.ply-positions[move.to]<=6) {
      ++out.shuffles;
      first(out.shuffle,example);
    }
    positions[move.from]=state.ply;
    const State before=state;
    const auto event=step(state,move,rules);
    if (history && visibility!=IdentityVisibility::AllIdentities) history->advance(before,state,event,rules);
    plans(view,observe(state,actor,visibility),move,rules,out,example);
  }
  ++out.games;
  out.truncated+=state.result==Result::Truncated;
}

double ratio(int count,int total) {return total ? static_cast<double>(count)/total : 0;}

void show(const char* field,const Example& e) {
  std::cout << ",\"" << field << "\":";
  if (!e.seed) {
    std::cout << "null";
    return;
  }
  std::cout << "{\"seed\":" << e.seed << ",\"ply\":" << e.ply << ",\"seat\":" << e.seat
            << ",\"from\":" << int(e.move.from) << ",\"to\":" << int(e.move.to)
            << ",\"before\":" << e.before << ",\"after\":" << e.after << '}';
}

void report(const std::string& name,IdentityVisibility visibility,const Totals& t,bool mine_split) {
  std::cout << std::setprecision(10) << "{\"policy\":\"" << name
            << "\",\"visibility\":\"" << (visibility==IdentityVisibility::AllIdentities ? "full" : "dark")
            << "\",\"first_seed\":900000,\"games\":" << t.games << ",\"truncated\":" << t.truncated
            << ",\"decisions\":" << t.decisions
            << ",\"visible_mine_hits_per_100\":" << 100*ratio(t.mines,t.decisions)
            << ",\"visible_mine_hits\":" << t.mines << ",\"forced_mine_hits\":" << t.forced_mines
            << ",\"visible_certain_loss_per_100\":" << 100*ratio(t.losses,t.decisions)
            << ",\"visible_certain_losses\":" << t.losses << ",\"forced_certain_losses\":" << t.forced_losses
            << ",\"flag_distance_regression_rate\":";
  if (t.flag_plans) std::cout << ratio(t.regressions,t.flag_plans);
  else std::cout << "null";
  std::cout << ",\"flag_plan_decisions\":" << t.flag_plans << ",\"flag_distance_regressions\":" << t.regressions
            << ",\"purposeless_move_rate\":" << ratio(t.purposeless,t.decisions)
            << ",\"purposeless_moves\":" << t.purposeless
            << ",\"shuffle_rate\":" << ratio(t.shuffles,t.decisions) << ",\"shuffle_moves\":" << t.shuffles
            << ",\"known_collision_branch_hits\":" << t.known_scores
            << ",\"selected_known_contacts\":" << t.known_selected;
  if (mine_split) std::cout << ",\"mine_by_attacker\":{\"engineer\":" << t.mine_attackers[0]
                            << ",\"bomb\":" << t.mine_attackers[1] << ",\"other\":" << t.mine_attackers[2] << '}';
  std::cout << ",\"examples\":{";
  std::cout << "\"unreachable\":" << unreachable;
  show("mine",t.mine);
  show("loss",t.loss);
  show("regression",t.regression);
  show("purposeless",t.idle);
  show("shuffle",t.shuffle);
  std::cout << "}}\n";
}
}

int main(int argc,char** argv) {
  using namespace c5;
  try {
    const bool mine_split=argc==6 && std::string(argv[5])=="--mine-split";
    expect_value(argc==5 || mine_split,"usage: full_information_bench RULES OBSERVATION POLICY GAMES [--mine-split]");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error),"invalid diagnostic rules");
    const auto visibility=validate_observation(read_text(argv[2]),rules);
    expect_value(visibility!=IdentityVisibility::AllyAndPublic,"diagnostic requires full or dark observation");
    const auto mode=simulation_policy(argv[3]);
    const int games=std::stoi(argv[4]);
    expect_value(games>0 && games<=4096,"diagnostic game count out of range");
    Totals totals;
    for (int n=0;n<games;++n) play(900000+static_cast<uint64_t>(n),rules,visibility,mode,totals);
    report(argv[3],visibility,totals,mine_split);
    return 0;
  } catch (const std::exception& error) {
    std::cerr << "ERROR: " << error.what() << '\n';
    return 1;
  }
}
