#include "../../sim/ladder.h"
#include "../w1/compare.h"
#include <cassert>
#include <chrono>

using namespace jq;

static void visibility_and_terminal_controls(const State& root,Move quiet,const Rules& rules) {
  std::vector<Move> replies;
  auto limit=root;
  limit.no_progress=rules.no_progress_limit-1;
  assert(loss_risk(limit,quiet,rules,replies)==LossRisk::Safe);
  limit=root;
  limit.ply=rules.truncation_cap-1;
  assert(loss_risk(limit,quiet,rules,replies)==LossRisk::Safe);
  const auto hidden=observe(root,root.to_move);
  std::vector<Move> hidden_moves;
  gen_moves(hidden,hidden.viewer,hidden_moves);
  const auto original_moves=hidden_moves;
  assert(!retain_best_risk(hidden,rules,hidden_moves) && hidden_moves==original_moves);
}

static void immediate_loss(const Rules& rules, bool exposed_flag) {
  auto view=ladder::empty_board(0);
  ladder::put(view,26,0,Flag);
  ladder::put(view,51,0,Bomb);
  ladder::put(view,56,1,Flag);
  ladder::put(view,exposed_flag ? 21 : 36,1,Company);
  ladder::put(view,116,3,Flag);
  ladder::put(view,96,3,Company);
  assert(ladder::valid(view,rules));
  const auto root=visible_terminal_board(view).value();
  const auto observation=observe(root,root.to_move,IdentityVisibility::AllIdentities);
  assert(!provable_team_win(observation,rules,nullptr));

  Rng rng(20261209);
  Move selected;
  const DecisionScorer scorer(observation,rules,simulation_policy("heuristic-all"),nullptr);
  const Move loss{51,56}, safe{51,50};
  assert(scorer.choose(rng,selected) && !(selected==loss));
  assert(is_legal(root,loss) && is_legal(root,safe));
  auto after=root;
  const auto loss_event=step(after,loss,rules);
  assert(after.result==Result::Team1Wins && loss_event.outcome==Outcome::BothRemoved);
  assert(loss_event.exit_reason[0]==ExitReason::MovablePiecesExhausted);
  std::vector<Move> replies;
  legal_moves(after,replies);
  assert(replies.empty());
  visibility_and_terminal_controls(root,safe,rules);
  after=root;
  step(after,safe,rules);
  assert(after.result==Result::Ongoing && after.to_move==1);
  legal_moves(after,replies);
  assert(!replies.empty());
  const auto wins=ladder::wins(after,rules,replies);
  if (exposed_flag) {
    const DecisionScorer flag_route(observation,rules,simulation_policy("flag-route"),nullptr);
    assert(flag_route.choose(rng,selected) && !(selected==loss));
    assert(std::find(wins.begin(),wins.end(),Move{21,26})!=wins.end());
    std::vector<Move> legal;
    legal_moves(root,legal);
    auto kept=legal;
    assert(legal.size()==6 && retain_best_risk(observation,rules,kept)==LossRisk::Reply);
    assert(kept.size()==5 && std::count(kept.begin(),kept.end(),selected)==1);
    for (const auto move:legal) {
      if (move==loss) continue;
      after=root;
      step(after,move,rules);
      assert(after.result==Result::Ongoing && after.to_move==1);
      legal_moves(after,replies);
      assert(!ladder::wins(after,rules,replies).empty());
    }
    std::cout<<"PASS already lost: one immediate loss, "<<kept.size()<<" moves with winning replies; selected a reply risk\n";
  } else {
    assert(wins.empty());
    std::cout<<"PASS direct-loss: excluded 51->56; 51->50 ongoing, "
             <<replies.size()<<" replies, 0 wins\n";
  }
}

static void turn_controls(const Rules& rules) {
  auto view=ladder::empty_board(0);
  ladder::put(view,26,0,Flag);
  ladder::put(view,36,0,Company);
  ladder::put(view,21,3,Marshal);
  ladder::put(view,116,3,Flag);
  const auto root=visible_terminal_board(view).value();
  const auto observation=observe(root,root.to_move,IdentityVisibility::AllIdentities);
  assert(ladder::valid(view,rules) && !provable_team_win(observation,rules,nullptr));
  std::vector<Move> legal, replies;
  legal_moves(root,legal);
  assert(!legal.empty());
  for (const auto move:legal) {
    auto after=root;
    step(after,move,rules);
    assert(after.result==Result::Ongoing && after.to_move==3);
    legal_moves(after,replies);
    const auto winning=ladder::wins(after,rules,replies);
    assert(std::find(winning.begin(),winning.end(),Move{21,26})!=winning.end());
  }
  std::cout<<"skipped eliminated seats: 0->3, all "<<legal.size()<<" root moves hand a win\n";

  ladder::put(view,56,1,Flag);
  ladder::put(view,55,1,Company);
  ladder::put(view,50,1,Mine);
  ladder::put(view,86,2,Flag);
  ladder::put(view,66,2,Company);
  assert(ladder::valid(view,rules));
  auto after=visible_terminal_board(view).value();
  const Move quiet{36,35};
  assert(is_legal(after,quiet));
  const auto event=step(after,quiet,rules);
  assert(after.result==Result::Ongoing && after.to_move==2 && !after.out[1]);
  assert(event.skipped_mask==(1u<<1));
  std::cout<<"blocked enemy skipped: scheduled 1, actual ally 2; excluded by ticket\n";
}

static double p99(std::vector<double>& samples) {
  std::sort(samples.begin(),samples.end());
  return samples[(99*samples.size()+99)/100-1];
}

static void timings(const Rules& rules) {
  using Clock=std::chrono::steady_clock;
  std::vector<double> baseline, changed, deltas;
  Rng layouts_rng(20261209);
  for (int seed=0;seed<1000;++seed) {
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    for (auto& layout:layouts) generate_layout(layout,layouts_rng);
    State state;
    init_state(state,layouts,seed%kSeats,rules);
    const auto view=observe(state,state.to_move,IdentityVisibility::AllIdentities);
    const DecisionScorer scorer(view,rules,simulation_policy("flag-route"),nullptr);
    const auto measure=[&](bool filter) {
      const auto start=Clock::now();
      Move move;
      Rng rng(static_cast<uint64_t>(seed));
      const bool picked=filter?scorer.choose(rng,move):
          provable_team_win(view,rules,nullptr).has_value() || w1::baseline_choose(scorer,rng,move);
      assert(picked);
      return std::chrono::duration<double,std::milli>(Clock::now()-start).count();
    };
    const auto first=measure(seed%2!=0), second=measure(seed%2==0);
    baseline.push_back(seed%2 ? second : first);
    changed.push_back(seed%2 ? first : second);
    deltas.push_back(changed.back()-baseline.back());
  }
  const double before=p99(baseline), after=p99(changed);
  std::cout<<"1000 full-information openings, paired alternating order, ms: baseline P99 "<<before
           <<", candidate P99 "<<after<<", P99 increase "<<after-before<<", paired delta P99 "<<p99(deltas)<<'\n';
}

int main(int argc,char** argv) {
  Rules rules;
  std::string error;
  if (!parse_rules(read_text("config/ruleset-selfplay.json"),rules,error)) {
    std::cerr<<error<<'\n';
    return 1;
  }
  turn_controls(rules);
  immediate_loss(rules,false);
  immediate_loss(rules,true);
  if (argc==2 && std::string(argv[1])=="--timing") timings(rules);
}
