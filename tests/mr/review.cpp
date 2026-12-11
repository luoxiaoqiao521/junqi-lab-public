#include "../../sim/selfplay_arena.h"
#include "../../sim/tactical_search.h"
#include "../v3m/native.h"
#include <set>
#include <tuple>

namespace {
using namespace jq;
using Results = std::vector<std::array<int,2>>;
constexpr auto full=IdentityVisibility::AllIdentities;
constexpr int truncated=3;

struct Plan {
  Rules rules;
  SimulationPolicy t1, heuristic;
  tactical::Limits proof;
  uint64_t stream;
  int cap, repeats;
  bool native=false;
};

struct Game {
  State state;
  ArenaHistories history;
  v3m::NativeLineup native;
};

bool threatened(const State& state, int seat, const Rules& rules) {
  const StateView board{state};
  for (int enemy=0; enemy<kSeats; ++enemy) {
    if (state.out[enemy] || team_of(enemy)==team_of(seat)) continue;
    std::vector<Move> moves;
    gen_moves(board,enemy,moves);
    for (const auto move : moves)
      if (state.seat_at[move.to]==seat && state.rank_at[move.to]==Flag &&
          resolve(state.rank_at[move.from],Flag,rules)!=Outcome::DefenderWins) return true;
  }
  return false;
}

StepInfo play(Game& game, Move move, const Rules& rules) {
  expect_value(is_legal(game.state,move),"illegal native move");
  const auto before=game.state;
  const auto event=step(game.state,move,rules);
  game.history.advance(before,game.state,event,rules);
  game.native.observe(game.state.ply,event);
  return event;
}

Move choose(Game& game, SimulationPolicy mode, const Rules& rules, uint64_t seed) {
  const auto view=observe(game.state,game.state.to_move,full);
  if (game.native) return game.native.choose(view);
  auto rng=Rng(mix_seed(seed,mix_seed(game.state.ply,game.state.to_move)));
  const auto scorer=game_scorer(view,rules,mode,game.history.at(mode));
  Move move;
  expect_value(scorer.choose(rng,move),"no native move");
  return move;
}

std::vector<Move> candidates(const Game& game, Move played, const Plan& plan) {
  const auto view=observe(game.state,game.state.to_move,full);
  const auto scorer=game_scorer(view,plan.rules,plan.t1,game.history.at(plan.t1));
  std::vector<std::tuple<int,int,int>> ranked;
  std::vector<Move> moves;
  legal_moves(game.state,moves);
  for (auto move : moves)
    if (!(move==played)) ranked.emplace_back(-scorer.score(move).total(),move.from,move.to);
  std::sort(ranked.begin(),ranked.end());
  std::vector<Move> out{played};
  for (size_t i=0; i<std::min<size_t>(4,ranked.size()); ++i)
    out.push_back({uint8_t(std::get<1>(ranked[i])),uint8_t(std::get<2>(ranked[i]))});
  return out;
}

int score(const State& state, int seat) {
  if (state.result==Result::Draw) return 1;
  if (state.result==Result::Team0Wins) return team_of(seat)==0 ? 2 : 0;
  if (state.result==Result::Team1Wins) return team_of(seat)==1 ? 2 : 0;
  return truncated;
}

std::array<int,2> rollout(const Game& root, Move move, SimulationPolicy mode,
                         const Plan& plan, uint64_t seed, bool native=false) {
  Game game{root.state,mode.flag_route_evidence ? root.history : ArenaHistories{},
            native ? v3m::NativeLineup(root.native) : v3m::NativeLineup{}};
  const int seat=game.state.to_move;
  play(game,move,plan.rules);
  const auto result=game.state.result;
  int reply=result==Result::Ongoing || result==Result::Truncated ? -1 : 0;
  bool in_reply_cycle=true;
  while (game.state.result==Result::Ongoing && game.state.ply<plan.cap) {
    const int actor=game.state.to_move;
    in_reply_cycle &= actor!=seat && game.state.ply-root.state.ply<=3;
    const auto action=choose(game,mode,plan.rules,seed);
    const auto event=play(game,action,plan.rules);
    if (reply<0 && in_reply_cycle && (event.eliminated_mask ||
        (game.state.result!=Result::Ongoing && game.state.result!=Result::Truncated)))
      reply=(seat-actor+kSeats)%kSeats;
  }
  return {score(game.state,seat),reply};
}

int best_candidate(const std::vector<Results>& screen) {
  int best=0;
  double gain=0;
  for (size_t i=1; i<screen.size(); ++i) {
    int sum=0, count=0;
    for (size_t j=0; j<screen[i].size(); ++j) {
      const int played=screen[0][j][0], other=screen[i][j][0];
      if (played==truncated || other==truncated) continue;
      sum+=other-played;
      ++count;
    }
    if (count>0 && double(sum)/count>gain) {
      best=int(i);
      gain=double(sum)/count;
    }
  }
  return best;
}

void print_results(const Results& results) {
  std::cout<<'[';
  for (size_t i=0; i<results.size(); ++i) {
    if (i) std::cout<<',';
    std::cout<<'['<<results[i][0]<<','<<results[i][1]<<']';
  }
  std::cout<<']';
}

void evaluate(const Game& game, const std::vector<Move>& moves, SimulationPolicy mode,
              const Plan& plan, uint64_t root_seed, bool native=false) {
  std::vector<Results> screen(moves.size());
  for (size_t i=0; i<moves.size(); ++i)
    for (int j=0; j<plan.repeats; ++j)
      screen[i].push_back(rollout(game,moves[i],mode,plan,mix_seed(root_seed,2*j),native));
  const int best=best_candidate(screen);
  Results played, alternative;
  for (int j=0; j<plan.repeats; ++j) {
    const auto seed=mix_seed(root_seed,2*j+1);
    played.push_back(rollout(game,moves[0],mode,plan,seed,native));
    alternative.push_back(best ? rollout(game,moves[best],mode,plan,seed,native) : played.back());
  }
  std::cout<<"{\"screen\":[";
  for (size_t i=0; i<screen.size(); ++i) {
    if (i) std::cout<<',';
    print_results(screen[i]);
  }
  std::cout<<"],\"best\":"<<best<<",\"played\":";
  print_results(played);
  std::cout<<",\"alternative\":";
  print_results(alternative);
  std::cout<<'}';
}

int forced_win(const State& root, const State& after, const Plan& plan) {
  const int winner=team_of(root.to_move)==0 ? 1 : -1;
  const auto proof=tactical::analyze(root,plan.rules,plan.proof);
  if (proof.value!=winner) return proof.budget_exhausted ? -1 : 0;
  const auto child=tactical::analyze(after,plan.rules,{plan.proof.depth-1,plan.proof.nodes});
  if (child.value==winner) return 0;
  return child.budget_exhausted ? -1 : 1;
}

const char* move_type(const State& root, const State& after, Move move, bool flag_threat, const Rules& rules) {
  if (root.rank_at[move.to]==Flag) return "flag";
  if (root.seat_at[move.to]!=kNone) return "capture";
  const auto& board=Board::get();
  for (auto node : board.road(move.to))
    if (root.rank_at[node]==Flag && team_of(root.seat_at[node])!=team_of(root.to_move))
      return "flag";
  if (flag_threat && !threatened(after,root.to_move,rules)) return "defense";
  return "quiet";
}

void review(const Game& game, Move move, const Plan& plan, uint64_t seed, uint64_t layout) {
  const auto& state=game.state;
  auto after=state;
  step(after,move,plan.rules);
  const auto moves=candidates(game,move,plan);
  const auto view=observe(state,state.to_move,full);
  const auto win=provable_team_win(view,plan.rules,nullptr);
  const auto team_win=team_of(state.to_move)==0 ? Result::Team0Wins : Result::Team1Wins;
  std::vector<Move> legal, replies;
  const auto own_risk=loss_risk(state,move,plan.rules,replies);
  if (own_risk!=LossRisk::Safe) legal_moves(state,legal);
  const bool safer=std::any_of(legal.begin(),legal.end(),[&](Move other) {
    return loss_risk(state,other,plan.rules,replies)>own_risk;
  });
  const bool threatened_flag=threatened(state,state.to_move,plan.rules);
  std::cout<<"{\"seed\":"<<seed<<",\"layout\":\""<<layout<<"\",\"ply\":"<<state.ply
           <<",\"seat\":"<<int(state.to_move)<<",\"type\":\""<<move_type(state,after,move,threatened_flag,plan.rules)
           <<"\",\"rank\":"<<int(state.rank_at[move.from])<<",\"threat\":"<<threatened_flag
           <<",\"retired\":"<<std::count(std::begin(state.out),std::end(state.out),true)
           <<",\"contact\":"<<(state.seat_at[move.to]!=kNone)
           <<",\"checks\":["<<(win && after.result!=team_win)<<','<<safer<<','<<forced_win(state,after,plan)
           <<"],\"moves\":[";
  for (size_t i=0; i<moves.size(); ++i) {
    if (i) std::cout<<',';
    std::cout<<'['<<int(moves[i].from)<<','<<int(moves[i].to)<<']';
  }
  const auto key=mix_seed(seed,mix_seed(state.ply,plan.stream));
  std::cout<<"],\"lineups\":[";
  evaluate(game,moves,plan.t1,plan,key,plan.native);
  std::cout<<',';
  evaluate(game,moves,plan.heuristic,plan,key);
  std::cout<<"]}\n";
}

void run(const Plan& plan, uint64_t seed, const std::set<int>& roots) {
  Rng rng(seed);
  ArenaOpening opening;
  uint64_t layout=0;
  for (auto& ranks : opening.layouts) {
    generate_layout(ranks,rng);
    for (const auto rank : ranks) layout=mix_seed(layout,rank+1);
  }
  Game game{State{},ArenaHistories{},v3m::NativeLineup(plan.native,plan.rules)};
  init_state(game.state,opening.layouts,plan.rules.random_first_seat ? rng.below(kSeats) : 0,plan.rules);
  game.history.add(game.state,plan.t1,plan.rules);
  auto pending=roots;
  uint64_t trajectory=0;
  while (game.state.result==Result::Ongoing && game.state.ply<plan.cap) {
    const auto move=choose(game,plan.t1,plan.rules,seed);
    if (pending.erase(game.state.ply)) review(game,move,plan,seed,layout);
    trajectory=mix_seed(trajectory,move.from*kNodes+move.to);
    play(game,move,plan.rules);
  }
  expect_value(pending.empty(),"listed root outside source game");
  std::cout<<"{\"seed\":"<<seed<<",\"layout\":\""<<layout<<"\",\"trajectory\":\""<<trajectory
           <<"\",\"plies\":"<<game.state.ply
           <<",\"result\":"<<score(game.state,0)<<"}\n";
}
}

int main(int argc, char** argv) {
  try {
    expect_value(argc>=4,"usage: review CONFIG SEED K [PLY...]");
    const auto cfg=parse_json(read_text(argv[1]));
    expect_value(cfg.at("schema").str()=="mr-full-v1","unsupported review config");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(cfg.at("rules").str()),rules,error) && !rules.ccw,"expected clockwise rules");
    expect_value(validate_observation(read_text(cfg.at("observation").str()),rules)==full,"expected full visibility");
    const auto& names=cfg.at("policies").array;
    expect_value(names.size()==2 && (names[0].str()=="flag-route-belief" || names[0].str()==private_policy_name)
                 && names[1].str()=="heuristic-3-all",
                 "unexpected policy lineup");
    const Plan plan{rules,simulation_policy("flag-route-belief"),simulation_policy(names[1].str()),
                    {cfg.at("proof_depth").integer(),uint64_t(cfg.at("proof_nodes").integer())},
                    uint64_t(cfg.at("continuation_seed").integer()),cfg.at("ply_cap").integer(),std::stoi(argv[3]),
                    names[0].str()==private_policy_name};
    expect_value(plan.repeats>=2 && plan.proof.depth>=2 && plan.proof.nodes>0 &&
                 plan.cap==rules.truncation_cap,"invalid budgets");
    std::set<int> roots;
    for (int i=4; i<argc; ++i) expect_value(roots.insert(std::stoi(argv[i])).second,"duplicate root");
    run(plan,std::stoull(argv[2]),roots);
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
