// Compiled beside the fingerprinted scan generator and its original headers.
#define main original_mr_scan_entry
#include "review.cpp"
#undef main
#include "../../sim/header.h"
#include "../../sim/replay.h"

namespace {
using ArmList=std::array<std::vector<int>,2>;
using Requests=std::map<int,ArmList>;

bool immediate_recapture(const State& child,Move move,int seat,const Rules& rules) {
  if (child.result!=Result::Ongoing || child.seat_at[move.to]!=seat ||
      team_of(child.to_move)==team_of(seat)) return false;
  std::vector<Move> replies;
  legal_moves(child,replies);
  const auto token=child.id_at[move.to];
  for (const auto reply : replies) {
    if (reply.to!=move.to) continue;
    State answered=child;
    step(answered,reply,rules);
    if (!answered.alive[token]) return true;
  }
  return false;
}

void action_info(const State& root,const DecisionScorer& scorer,Move move,const Plan& plan,bool prove) {
  auto child=root;
  const auto event=step(child,move,plan.rules);
  const auto win=team_of(root.to_move)==0 ? Result::Team0Wins : Result::Team1Wins;
  const int winner=team_of(root.to_move)==0 ? 1 : -1;
  const auto piece=Board::get().node(move.from);
  const auto target=Board::get().node(move.to);
  const bool forced=child.result==win || (prove && tactical::analyze(
      child,plan.rules,{plan.proof.depth-1,plan.proof.nodes}).value==winner);
  std::cout<<"{\"move\":["<<int(move.from)<<','<<int(move.to)
           <<"],\"coords\":[["<<int(piece.gc)<<','<<int(piece.gr)<<"],["
           <<int(target.gc)<<','<<int(target.gr)<<"]],\"rank\":"<<int(root.rank_at[move.from])
           <<",\"target\":"<<int(root.rank_at[move.to])<<",\"collision\":"<<int(event.outcome)
           <<",\"recapture\":"<<immediate_recapture(child,move,root.to_move,plan.rules)
           <<",\"forced\":"<<forced<<",\"score\":"<<dump_json(decision_record(scorer,move))<<'}';
}

void paired_arms(const Game& game,const std::vector<Move>& moves,const std::vector<int>& arms,
                 SimulationPolicy mode,const Plan& plan,uint64_t root_seed) {
  expect_value(!arms.empty() && arms.front()==0,"played arm is required");
  std::cout<<'[';
  for (size_t i=0;i<arms.size();++i) {
    const int arm=arms[i];
    expect_value(arm>=0 && size_t(arm)<moves.size(),"candidate no longer exists");
    if (i) std::cout<<',';
    std::cout<<"{\"arm\":"<<arm<<",\"outcomes\":";
    Results result;
    for (int j=0;j<plan.repeats;++j)
      result.push_back(rollout(game,moves[arm],mode,plan,mix_seed(root_seed,j)));
    print_results(result);
    std::cout<<'}';
  }
  std::cout<<']';
}

void measure(const Game& game,Move played,const ArmList& arms,const Plan& plan,uint64_t seed,bool prove) {
  const auto& state=game.state;
  const auto moves=candidates(game,played,plan);
  const auto view=observe(state,state.to_move,full);
  const auto scorer=game_scorer(view,plan.rules,plan.t1,game.history.at(plan.t1));
  const auto key=mix_seed(seed,mix_seed(state.ply,plan.stream));
  std::cout<<"{\"ply\":"<<state.ply<<",\"seat\":"<<int(state.to_move)<<",\"actions\":[";
  for (size_t i=0;i<moves.size();++i) {
    if (i) std::cout<<',';
    action_info(state,scorer,moves[i],plan,prove);
  }
  std::cout<<"],\"lineups\":[";
  paired_arms(game,moves,arms[0],plan.t1,plan,key);
  std::cout<<',';
  paired_arms(game,moves,arms[1],plan.heuristic,plan,key);
  std::cout<<"]}\n";
}

void generate(const Plan& plan,uint64_t seed,Requests requests,const std::string& path,
              const std::string& rule_text,const std::string& observation,bool prove) {
  Rng rng(seed);
  ArenaOpening opening;
  uint64_t layout=0,trajectory=0;
  for (auto& ranks:opening.layouts) {
    generate_layout(ranks,rng);
    for (const auto rank:ranks) layout=mix_seed(layout,rank+1);
  }
  Game game;
  const int first=plan.rules.random_first_seat ? int(rng.below(kSeats)) : 0;
  init_state(game.state,opening.layouts,first,plan.rules);
  game.history.add(game.state,plan.t1,plan.rules);
  std::ofstream log(path,std::ios::binary);
  expect_value(bool(log),"cannot open replay output");
  write_header(log,seed,plan.rules,rule_text,observation,first,opening.layouts,
               "flag-route-belief",MatchKind::FourSeats,"",true);
  log<<frame_json(game.state,nullptr,full)<<'\n';
  while (game.state.result==Result::Ongoing && game.state.ply<plan.cap) {
    const auto move=choose(game,plan.t1,plan.rules,seed);
    const auto job=requests.find(game.state.ply);
    if (job!=requests.end()) {
      measure(game,move,job->second,plan,seed,prove);
      requests.erase(job);
    }
    const auto view=observe(game.state,game.state.to_move,full);
    const auto scorer=game_scorer(view,plan.rules,plan.t1,game.history.at(plan.t1));
    const auto decision=decision_record(scorer,move);
    const auto event=play(game,move,plan.rules);
    log<<decision_frame(game.state,event,decision,full,true)<<'\n';
    trajectory=mix_seed(trajectory,move.from*kNodes+move.to);
  }
  log.flush();
  expect_value(requests.empty() && bool(log),"incomplete replay output");
  std::cout<<"{\"seed\":"<<seed<<",\"layout\":\""<<layout<<"\",\"trajectory\":\""<<trajectory
           <<"\",\"plies\":"<<game.state.ply<<",\"result\":"<<score(game.state,0)<<"}\n";
}

Requests read_requests(const Json& packet) {
  Requests requests;
  for (const auto& item:packet.at("roots").array) {
    ArmList arms;
    const auto& source=item.at("arms").array;
    expect_value(source.size()==arms.size(),"lineup request shape");
    for (size_t i=0;i<arms.size();++i)
      for (const auto& arm:source[i].array) arms[i].push_back(arm.integer());
    expect_value(requests.emplace(item.at("ply").integer(),std::move(arms)).second,"duplicate requested ply");
  }
  return requests;
}
}

int main(int argc,char** argv) {
  try {
    if (argc==3 && std::string_view(argv[1])=="verify") {
      replay(argv[2]);
      return 0;
    }
    expect_value(argc==5,"usage: cases SCAN_CONFIG CASE_CONFIG REQUEST REPLAY");
    const auto scan=parse_json(read_text(argv[1]));
    const auto cases=parse_json(read_text(argv[2]));
    const auto request=parse_json(read_text(argv[3]));
    expect_value(scan.at("schema").str()=="mr-full-v1" && cases.at("schema").str()=="mr-cases-v1","invalid case schema");
    const auto rules_text=dump_json(parse_json(read_text(scan.at("rules").str())));
    const auto observation=dump_json(parse_json(read_text(scan.at("observation").str())));
    Rules rules;
    std::string error;
    expect_value(parse_rules(rules_text,rules,error) && !rules.ccw &&
                 validate_observation(observation,rules)==full,"invalid review profile");
    const Plan plan{rules,simulation_policy("flag-route-belief"),simulation_policy("heuristic-3-all"),
                    {scan.at("proof_depth").integer(),uint64_t(scan.at("proof_nodes").integer())},
                    uint64_t(cases.at("stream").integer()),scan.at("ply_cap").integer(),cases.at("repeats").integer()};
    expect_value(plan.repeats==40 && plan.cap==rules.truncation_cap,"invalid case budget");
    generate(plan,std::stoull(request.at("seed").str()),read_requests(request),argv[4],
             rules_text,observation,request.at("prove").boolean());
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
