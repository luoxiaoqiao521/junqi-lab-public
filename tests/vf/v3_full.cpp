#define main fv_existing_entry
#include "../fv/match.cpp"
#undef main
#include "../../private/v3_native/player.h"
#include "../../sim/replay.h"

namespace {

// Read the latched fallback flag without changing the frozen port or its build.
struct SyncProbe { friend bool v3::Player::* sync_flag(SyncProbe); };
template<bool v3::Player::*Flag> struct ReadSyncFlag {
  friend bool v3::Player::* sync_flag(SyncProbe) { return Flag; }
};
template struct ReadSyncFlag<&v3::Player::sync_broken>;

struct Native {
  Native(int seat,const Rules& rules) : player({seat,rules,{0,next_seat(0,rules),2,next_seat(2,rules)},1000}) {}

  Move choose(const Observation& view) {
    const auto move=player.choose(view,events);
    if (player.*sync_flag(SyncProbe{}))
      throw std::runtime_error("v3-native synchronization fallback at ply "+std::to_string(view.ply));
    events.clear();
    return move;
  }

  void observe(int ply,const StepInfo& event) {
    events.push_back({ply,event.seat,event.move,event.outcome,event.revealed_mask,
                      event.eliminated_mask,event.skipped_mask});
  }

  v3::Player player;
  std::vector<PrivatePublicEvent> events;
};

struct Match {
  const Rules& rules;
  SimulationPolicy companions;
  int focal;
  Move choose(const State& state,const DecisionHistory& history,Rng& random) const {
    const auto view=observe(state,state.to_move,full);
    Move move;
    auto scorer=game_scorer(view,rules,state.to_move==focal ? t1 : companions,&history,nullptr,full);
    expect_value(scorer.choose(random,move),"VF baseline policy failed to select a move");
    return move;
  }
};

struct Leg {
  Leg(const State& opening,const Rules& rules,uint64_t seed)
    : state(opening),history(state,t1,rules),random(streams(seed)) {}

  StepInfo play(Move move,const Rules& rules) {
    const auto event=apply_move(state,history,move,rules);
    reason=event.end_reason;
    for (const int value : {int(event.seat),int(move.from),int(move.to),int(event.outcome),
                            int(event.revealed_mask),int(event.eliminated_mask),int(event.skipped_mask)})
      trajectory=mix_seed(trajectory,value);
    return event;
  }

  void output() const {
    std::cout<<"{\"result\":"<<int(state.result)<<",\"end_reason\":\""<<end_names[int(reason)]
             <<"\",\"plies\":"<<state.ply<<",\"trajectory\":\""<<trajectory<<"\"}";
  }

  State state;
  DecisionHistory history;
  std::array<Rng,kSeats> random;
  EndReason reason=EndReason::None;
  uint64_t trajectory=0;
};

void finish(Leg& leg,const Match& match) {
  while (leg.state.result==Result::Ongoing) {
    const int seat=leg.state.to_move;
    leg.play(match.choose(leg.state,leg.history,leg.random[seat]),match.rules);
  }
}

void pair(const State& opening,const Match& match,uint64_t seed) {
  Leg leg(opening,match.rules,seed);
  Native native(match.focal,match.rules);
  std::cout<<"\"divergence\":";
  while (leg.state.result==Result::Ongoing) {
    const int seat=leg.state.to_move;
    const auto old=match.choose(leg.state,leg.history,leg.random[seat]);
    if (seat==match.focal) {
      const auto next=native.choose(observe(leg.state,seat,full));
      if (!(old==next)) {
        // Change exactly one move for the divergence estimate, then use the
        // baseline line-up and the same per-seat streams on both branches.
        std::cout<<"{\"ply\":"<<leg.state.ply<<",\"old\":";
        move_json(old);
        std::cout<<",\"new\":";
        move_json(next);
        auto continuation_leg=leg, candidate_leg=leg;
        continuation_leg.play(next,match.rules);
        finish(continuation_leg,match);
        std::cout<<",\"one_move\":";
        continuation_leg.output();
        std::cout<<"},\"native\":";
        auto event=candidate_leg.play(next,match.rules);
        native.observe(candidate_leg.state.ply,event);
        while (candidate_leg.state.result==Result::Ongoing) {
          const int actor=candidate_leg.state.to_move;
          const auto action=actor==match.focal ? native.choose(observe(candidate_leg.state,actor,full)) :
              match.choose(candidate_leg.state,candidate_leg.history,candidate_leg.random[actor]);
          event=candidate_leg.play(action,match.rules);
          native.observe(candidate_leg.state.ply,event);
        }
        candidate_leg.output();
        std::cout<<",\"baseline\":";
        leg.play(old,match.rules);
        finish(leg,match);
        leg.output();
        return;
      }
    }
    const auto event=leg.play(old,match.rules);
    native.observe(leg.state.ply,event);
  }
  std::cout<<"null,\"native\":";
  leg.output();
  std::cout<<",\"baseline\":";
  leg.output();
}

void smoke(const State& opening,const Rules& rules,uint64_t seed,const char* replay) {
  Leg leg(opening,rules,seed);
  std::ifstream log(replay,std::ios::binary);
  std::string line;
  expect_value(bool(std::getline(log,line)),"missing smoke replay header");
  Rules logged_rules;
  IdentityVisibility visibility;
  const auto header=parse_json(line);
  const auto initial=replay_initial(header,logged_rules,&visibility);
  expect_value(header.at("policy").str()==private_policy_name && visibility==full &&
               same_observation(observe(initial,initial.to_move,full),observe(opening,opening.to_move,full)),
               "smoke replay metadata or layout mismatch");
  expect_value(bool(std::getline(log,line)) && frame_json(opening,nullptr,full)==line,
               "smoke replay opening frame mismatch");
  std::array<Native,kSeats> players{Native(0,rules),Native(1,rules),Native(2,rules),Native(3,rules)};
  while (leg.state.result==Result::Ongoing) {
    const int seat=leg.state.to_move;
    const auto move=players[seat].choose(observe(leg.state,seat,full));
    const auto event=leg.play(move,rules);
    expect_value(bool(std::getline(log,line)) && frame_json(leg.state,&event,full,rules.eliminate_exhausted_movers)==line,
                 "smoke replay event differs from the synchronization-checked native leg");
    for (auto& player:players) player.observe(leg.state.ply,event);
  }
  expect_value(!std::getline(log,line),"smoke replay contains extra events");
  std::cout<<"\"smoke\":";
  leg.output();
}

void run(const Rules& rules,uint64_t seed,std::string_view mode,const char* replay) {
  Rng layouts_rng(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  uint64_t layout=0;
  for (auto& seat:layouts) {
    generate_layout(seat,layouts_rng);
    for (const int rank:seat) layout=mix_seed(layout,rank+1);
  }
  const int first=rules.random_first_seat ? int(layouts_rng.below(kSeats)) : 0;
  State opening;
  init_state(opening,layouts,first,rules);
  std::cout<<"{\"seed\":\""<<seed<<"\",\"layout\":\""<<layout<<"\",\"first\":"<<first<<',';
  if (mode=="smoke") smoke(opening,rules,seed,replay);
  else {
    expect_value(mode=="t1" || mode=="heuristic","invalid VF lineup");
    std::cout<<"\"seats\":[";
    for (int focal=0;focal<kSeats;++focal) {
      if (focal) std::cout<<',';
      std::cout<<"{\"focal\":"<<focal<<',';
      pair(opening,{rules,mode=="t1" ? t1 : heuristic,focal},seed);
      std::cout<<'}';
    }
    std::cout<<']';
  }
  std::cout<<"}\n";
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc>=4 && (std::string_view(argv[3])=="smoke" ? argc==5 : argc==4),
                 "usage: vf_v3_full RULES SEED smoke REPLAY | t1 | heuristic");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error) && !rules.ccw && !rules.marshal_reveals_flag,
                 "VF requires the CW no-reveal profile");
    run(rules,std::stoull(argv[2]),argv[3],argc==5 ? argv[4] : nullptr);
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
