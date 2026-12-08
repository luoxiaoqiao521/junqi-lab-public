#include "../sim/arena_protocol.h"
#include "../sim/opening_prior_file.h"
#include "p0_3_windows.h"
#include <chrono>
#include <iostream>

using namespace jq;

namespace {
struct LiveTelemetry {
  using Clock=std::chrono::steady_clock;
  std::optional<DecisionHistory> probe;
  std::vector<std::array<int64_t,2>> timings;
  int64_t pending=0;
  int checked=0, ranks=0;

  LiveTelemetry(const State& opening,SimulationPolicy mode,const Rules& rules) {
    if (!mode.live_belief) probe.emplace(opening,simulation_policy("flag-route-belief"),rules);
  }
  static int64_t elapsed(Clock::time_point start) {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();
  }
  void choice(Clock::time_point start) {
    const auto select=elapsed(start);
    timings.push_back({select,pending+select});
    pending=0;
  }
  void check(const State& state,const DecisionHistory& history) {
    const auto view=observe(state,kNone);
    const auto& masks=probe ? probe->marks() : history.marks();
    for (int node=0;node<kNodes;++node) if (view.seat_at(node)>=0) {
      if (!(compatible_rank_mask(view,masks,node)&(1u<<state.rank_at[node])))
        throw std::runtime_error("live mask excludes referee rank at ply "+std::to_string(state.ply)+
                                 ", public node "+std::to_string(node));
      ++ranks;
    }
    ++checked;
  }
  void after(const State& before,const State& state,const StepInfo& event,const Rules& rules,DecisionHistory& history) {
    const auto start=Clock::now();
    history.advance(before,state,event,rules);
    pending+=elapsed(start);
    if (probe) probe->advance(before,state,event,rules);
  }
  void write(std::ostream& out) const {
    out<<",\"live_audit\":{\"decisions\":"<<checked<<",\"rank_checks\":"<<ranks<<",\"violations\":0,\"ns\":[";
    bool comma=false;
    for (const auto& row:timings) {
      if (comma) out<<',';
      comma=true;
      out<<'['<<row[0]<<','<<row[1]<<']';
    }
    out<<"]}";
  }
};

struct Windows {
  PublicReplyHistory history;
  std::vector<std::pair<int,bool>> missed;
  int w1_roots=0, chosen_w1=0, w1_flag_roots=0, certified=0;
  int first_w1=-1, first_w2=-1, first_ge5=-1, first_w3=-1, first_w3_entry_ge5=-1;
  bool selected_w1=false;

  explicit Windows(const State& opening):history(opening,true,true) {}

  void root(const State& state,const DecisionScorer& scorer,Move choice,const Rules& rules) {
    const auto known=review_taxonomy::public_support(state,history);
    const auto scan=p0::classify(scorer.view,known,state.out,rules);
    if (scan.hit[p0::W2] && first_w2<0) first_w2=state.ply;
    if (scan.hit[p0::Positive] && first_ge5<0) first_ge5=state.ply;
    if (scan.hit[p0::W3] && first_w3<0) {
      first_w3=state.ply;
      if (scan.hit[p0::Positive]) first_w3_entry_ge5=state.ply;
    }
    selected_w1=std::find(scan.winning_actions.begin(),scan.winning_actions.end(),choice)!=scan.winning_actions.end();
    if (scorer.certified_flag>=0) {
      expect_value(choice.to==scorer.certified_flag && state.rank_at[choice.to]==Flag && selected_w1,
                   "certified selection contradicts the public root or referee");
      ++certified;
    }
    if (!scan.hit[p0::W1]) return;
    if (first_w1<0) first_w1=state.ply;
    ++w1_roots;
    chosen_w1+=selected_w1;
    const bool flag=std::any_of(scan.winning_actions.begin(),scan.winning_actions.end(),[&](Move win) {
      return compatible_rank_mask(scorer.view,known,win.to)==(1u<<Flag);
    });
    w1_flag_roots+=flag;
    if (!selected_w1) missed.emplace_back(state.ply,flag);
  }

  void record(const State& before,const State& after,const StepInfo& event,int focal,const Rules& rules) {
    if (event.seat==focal && selected_w1)
      expect_value(after.result==(team_of(focal)==0 ? Result::Team0Wins : Result::Team1Wins),
                   "selected public W1 action did not win");
    history.advance_settlement(before,after,event,rules);
  }

  void write(std::ostream& out) const {
    out << ",\"windows\":{\"w1_roots\":"<<w1_roots<<",\"chosen_w1\":"<<chosen_w1
        <<",\"w1_flag_roots\":"<<w1_flag_roots<<",\"certified\":"<<certified
        <<",\"first_w1\":"<<first_w1<<",\"first_w2\":"<<first_w2<<",\"first_ge5\":"<<first_ge5
        <<",\"first_w3_entry_ge5\":"<<first_w3_entry_ge5<<",\"missed\":[";
    bool comma=false;
    for (const auto& [ply,flag]:missed) {
      out << (comma ? "," : "") << '[' << ply << ',' << flag << ']';
      comma=true;
    }
    out << "]}";
  }
};

Move external_move(const State& state) {
  const auto turn=seat_decision(state);
  std::cout<<arena_development_turn(turn,{},1)<<std::endl;
  const auto act=arena_read();
  expect_value(act.at("episode").integer()==1 && act.at("ply").integer()==state.ply,"stale external move");
  const auto move=arena_move(act.at("move"));
  expect_value(std::find(turn.actions.begin(),turn.actions.end(),move)!=turn.actions.end(),"illegal external move");
  return move;
}

Move focal_move(const State& state, const Rules& rules, SimulationPolicy mode,
                const std::optional<DecisionHistory>& history,Rng& rng,const OpeningPrior* prior,Windows* windows) {
  const auto view=observe(state,state.to_move);
  const auto scorer=game_scorer(view,rules,mode,history ? &*history : nullptr,prior);
  Move move;
  expect_value(scorer.choose(rng,move),"focal policy had no move");
  if (windows) windows->root(state,scorer,move,rules);
  return move;
}

void run_match(const std::string& raw,const Rules& rules,uint64_t seed,int focal,SimulationPolicy mode,
               const OpeningPrior* prior,bool report_windows,bool audit_live) {
  Rng opening_rng(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  uint64_t fingerprint=0;
  for (auto& row:layouts) generate_layout(row,opening_rng);
  for (const auto& row:layouts) for (int rank:row) fingerprint=mix_seed(fingerprint,rank+1);
  const int first=rules.random_first_seat ? int(opening_rng.below(kSeats)) : 0;
  State state;
  init_state(state,layouts,first,rules);
  auto history=decision_history(state,mode,rules);
  std::optional<LiveTelemetry> telemetry;
  if (audit_live) telemetry.emplace(state,mode,rules);
  std::optional<Windows> windows;
  if (report_windows) windows.emplace(state);
  arena_referee_init(state,rules,1,raw,"1111");
  EndReason end=EndReason::None;
  Rng rng(mix_seed(seed,static_cast<uint64_t>(focal)+1));
  while (state.result==Result::Ongoing && state.ply<400) {
    const bool focal_turn=state.to_move==focal;
    const auto start=telemetry && focal_turn ? LiveTelemetry::Clock::now() : LiveTelemetry::Clock::time_point{};
    const auto move=focal_turn ?
        focal_move(state,rules,mode,history,rng,prior,windows ? &*windows : nullptr) : external_move(state);
    if (telemetry) {
      if (focal_turn) telemetry->choice(start);
      telemetry->check(state,*history);
    }
    expect_value(is_legal(state,move),"referee rejected move");
    const auto before=state;
    const auto event=step(state,move,rules);
    if (telemetry) telemetry->after(before,state,event,rules,*history);
    else if (history) history->advance(before,state,event,rules);
    if (windows) windows->record(before,state,event,focal,rules);
    end=event.end_reason;
    std::cout<<"{\"type\":\"step\",\"event\":";
    arena_event_json(std::cout,arena_public_event(state.ply,event));
    std::cout<<'}'<<std::endl;
  }
  const bool capped=state.result==Result::Ongoing;
  const auto result=capped ? Result::Truncated : state.result;
  std::cout<<"{\"type\":\"end\",\"result\":"<<int(result)<<",\"plies\":"<<state.ply
           <<",\"opening\":\""<<fingerprint<<"\",\"end_reason\":\""
           <<(capped ? "fixed-eval-cap" : end_names[int(end)])<<"\"";
  if (windows) windows->write(std::cout);
  if (telemetry) telemetry->write(std::cout);
  std::cout<<'}'<<std::endl;
}
}

int main(int argc, char** argv) {
  const bool audit_live=argc>1 && std::string(argv[1])=="--live-audit";
  try {
    const bool windows=argc>1 && std::string(argv[1])=="--windows";
    if (windows || audit_live) {++argv; --argc;}
    expect_value(argc==5 || argc==6,"usage: c2_evidence_match [--windows|--live-audit] RULES SEED FOCAL POLICY [PRIOR]");
    const auto raw=read_text(argv[1]);
    Rules rules;
    std::string error;
    expect_value(parse_rules(raw,rules,error),"invalid match rules");
    const int focal=std::stoi(argv[3]);
    const auto mode=simulation_policy(argv[4]);
    expect_value(focal>=0 && focal<kSeats && (mode.flag_route || mode.flag_route_evidence),"invalid match arm");
    expect_value(!audit_live || mode.certified_flag,"live audit requires certified or live policy");
    const auto prior=load_opening_prior(argc==6 ? argv[5] : nullptr);
    run_match(raw,rules,std::stoull(argv[2]),focal,mode,prior ? &prior->weights : nullptr,windows,audit_live);
    return 0;
  } catch (const std::exception& error) {
    if (audit_live)
      std::cout<<"{\"type\":\"fault\",\"reason\":"<<quote_json(error.what())<<'}'<<std::endl;
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
