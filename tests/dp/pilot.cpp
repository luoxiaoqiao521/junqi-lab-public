#define main nb_diagnostic_main
#include "../nb/diagnostic.cpp"
#undef main
#include "../../sim/dark_proof.h"

namespace {

struct Pilot {
  int eligible=0, won=0, overrides=0, budget=0, ambiguous=0, missed=0, recovered=0;
  std::vector<long long> latency, attempts;
};

bool missed(const State& before,const State& after,Move actual,const Rules& rules,tactical::Limits limits) {
  const int win=team_of(before.to_move)==0 ? 1 : -1;
  const auto alternative=tactical::analyze(before,rules,limits);
  if (alternative.value!=win || (alternative.move && *alternative.move==actual)) return false;
  const auto played=tactical::analyze(after,rules,{limits.depth-1,limits.nodes});
  return played.value!=win && !(after.result==Result::Ongoing && played.value==0 && played.depth<limits.depth-1);
}

void output(const Pilot& stats,uint64_t seed,uint64_t opening,uint64_t trajectory,const State& state) {
  std::cout<<"{\"seed\":"<<seed<<",\"opening\":\""<<opening<<"\",\"trajectory\":\""<<trajectory
           <<"\",\"result\":"<<int(state.result)<<",\"plies\":"<<state.ply<<",\"eligible\":"<<stats.eligible
           <<",\"won\":"<<stats.won<<",\"overrides\":"<<stats.overrides<<",\"budget\":"<<stats.budget
           <<",\"ambiguous\":"<<stats.ambiguous<<",\"missed\":"<<stats.missed<<",\"recovered\":"<<stats.recovered;
  const auto times=[](const char* name,const std::vector<long long>& data) {
    std::cout<<",\""<<name<<"\":[";
    for (size_t i=0;i<data.size();++i) {
      if (i) std::cout<<',';
      std::cout<<data[i];
    }
    std::cout<<']';
  };
  times("latency_ns",stats.latency);
  times("attempt_ns",stats.attempts);
  std::cout<<"}\n";
}

void measure(uint64_t seed,const Rules& rules,dark_proof::Limits limits,bool diagnostic) {
  Rng rng(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  uint64_t opening=0, trajectory=0;
  for (auto& layout:layouts) {
    generate_layout(layout,rng);
    for (int rank:layout) opening=mix_seed(opening,rank+1);
  }
  State state;
  init_state(state,layouts,rules.random_first_seat ? int(rng.below(kSeats)) : 0,rules);
  PublicReplyHistory history(state,true,true);
  history.refine_live_opening();
  PrivatePlayers players(true,rules,true);
  Pilot stats;
  while (state.result==Result::Ongoing) {
    const auto view=observe(state,state.to_move);
    Move move;
    players.choose(view,move);
    expect_value(is_legal(state,move),"native policy selected an illegal move");
    const auto start=dark_proof::Clock::now();
    const auto evidence=history.public_support(view);
    const bool eligible=dark_proof::eligible(view,evidence);
    const auto proof=eligible ? dark_proof::prove(view,evidence,rules,limits) : dark_proof::Proof{};
    const auto elapsed=std::chrono::duration_cast<std::chrono::nanoseconds>(dark_proof::Clock::now()-start).count();
    stats.latency.push_back(elapsed);
    if (eligible) stats.attempts.push_back(elapsed);
    stats.eligible+=eligible;
    stats.won+=bool(proof.move);
    stats.overrides+=proof.move && !(*proof.move==move);
    stats.budget+=proof.budget;
    stats.ambiguous+=proof.ambiguous && !proof.move;
    const State before=state;
    const auto event=step(state,move,rules);
    if (diagnostic && all_enemy_flags_known(observe(before,kNone),history) &&
        missed(before,state,move,rules,{5,25000})) {
      ++stats.missed;
      stats.recovered+=proof.move && !(*proof.move==move);
    }
    players.observe({state.ply,event.seat,event.move,event.outcome,event.revealed_mask,
                     event.eliminated_mask,event.skipped_mask});
    history.advance_live(before,state,event,rules);
    const auto e=arena_public_event(state.ply,event);
    for (int field:{e.ply,e.actor,e.from,e.to,e.collision,e.reveal,e.retired,e.skipped})
      trajectory=mix_seed(trajectory,field);
  }
  output(stats,seed,opening,trajectory,state);
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==5,"pilot needs rules, seed, config, diagnostic switch");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error) && !rules.ccw,"pilot requires CW rules");
    const auto cfg=parse_json(read_text(argv[3]));
    const int depth=cfg.at("depth").integer(), nodes=cfg.at("nodes").integer(), time=cfg.at("timeout_ms").integer();
    expect_value(cfg.at("schema").str()=="dp-dark-proof-v1" && depth==5 && nodes==25000 && time>0,
                 "invalid proof budgets");
    measure(std::stoull(argv[2]),rules,{depth,unsigned(nodes),std::chrono::milliseconds(time)},std::string_view(argv[4])=="1");
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
