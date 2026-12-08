#pragma once
#include "config.h"
#include "opening_prior_file.h"
#include "selfplay_arena_samples.h"
#include "../core/layout.h"
#include <atomic>
#include <charconv>
#include <future>
#include <iostream>

namespace jq {
struct ArenaOpening {
  int8_t layouts[kSeats][kPiecesPerSeat]{};
};

inline ArenaOpening arena_opening(const char* path) {
  // Layout files contain a JSON array of four rank arrays in physical seat order.
  try {
    const auto doc=parse_json(read_text(path));
    expect_value(doc.type=='a' && doc.array.size()==kSeats,"invalid layout shape");
    ArenaOpening opening;
    for (int seat=0;seat<kSeats;++seat) {
      const auto& row=doc.array[seat];
      expect_value(row.type=='a' && row.array.size()==kPiecesPerSeat,"invalid seat layout shape");
      for (int slot=0;slot<kPiecesPerSeat;++slot) {
        const int rank=row.array[slot].integer();
        expect_value(rank>=0 && rank<RankCount,"invalid layout rank");
        opening.layouts[seat][slot]=static_cast<int8_t>(rank);
      }
      expect_value(valid_layout(opening.layouts[seat]),"invalid deployment");
    }
    return opening;
  } catch (const std::runtime_error&) {
    throw std::runtime_error("invalid arena layout file");
  }
}

struct SelfplayArena {
  Rules rules;
  IdentityVisibility visibility=IdentityVisibility::OwnAndPublic;
  uint64_t first_seed=0, observation_hash=0, rule_hash=0, prior_hash=0;
  size_t games=0, threads=1;
  std::array<std::string,kSeats> names;
  std::array<SimulationPolicy,kSeats> policies;
  std::optional<std::string> candidate;
  std::optional<SimulationPolicy> candidate_policy;
  SimulationPolicy baseline=simulation_policy("flag-route-belief");
  std::optional<LoadedOpeningPrior> prior;
  std::vector<ArenaOpening> openings;
  std::filesystem::path samples;
};

inline uint64_t arena_number(const std::string& arg) {
  uint64_t value=0;
  const auto end=arg.data()+arg.size();
  const auto parsed=std::from_chars(arg.data(),end,value);
  expect_value(parsed.ec==std::errc{} && parsed.ptr==end,"invalid arena integer");
  return value;
}

inline SelfplayArena arena_arguments(int argc,char** argv) {
  expect_value(argc>=10,"Usage: junqi selfplay-arena SEED COUNT RULES OBS S0 S1 S2 S3 "
                       "[--threads N] [--candidate POLICY] [--layout FILE]... [--samples DIR] "
                       "[--prior FILE|none] [--visibility own|ally|all]");
  SelfplayArena cfg;
  cfg.first_seed=arena_number(argv[2]);
  const auto count=arena_number(argv[3]);
  const auto max_games=std::vector<std::string>().max_size();
  expect_value(count && count<=max_games && cfg.first_seed<=UINT64_MAX-(count-1),"invalid arena game range");
  cfg.games=static_cast<size_t>(count);
  std::string error;
  if (!parse_rules(dump_json(parse_json(read_text(argv[4]))),cfg.rules,error))
    throw std::runtime_error(error);
  cfg.rule_hash=rules_hash(cfg.rules);
  for (int seat=0;seat<kSeats;++seat) {
    cfg.names[seat]=argv[6+seat];
    cfg.policies[seat]=simulation_policy(cfg.names[seat]);
  }
  bool no_prior=false;
  for (int i=10;i<argc;i+=2) {
    const std::string option=argv[i];
    expect_value(i+1<argc && argv[i+1][0],"arena option requires a value");
    if (option=="--threads") {
      const auto threads=arena_number(argv[i+1]);
      expect_value(threads>0,"arena thread count must be positive");
      cfg.threads=static_cast<size_t>(std::min<uint64_t>(threads,cfg.games));
    } else if (option=="--candidate") {
      cfg.candidate=argv[i+1];
      cfg.candidate_policy=simulation_policy(*cfg.candidate);
    } else if (option=="--layout") cfg.openings.push_back(arena_opening(argv[i+1]));
    else if (option=="--samples") cfg.samples=argv[i+1];
    else if (option=="--visibility") {
      const std::string value=argv[i+1];
      if (value=="own") cfg.visibility=IdentityVisibility::OwnAndPublic;
      else if (value=="ally") cfg.visibility=IdentityVisibility::AllyAndPublic;
      else if (value=="all") cfg.visibility=IdentityVisibility::AllIdentities;
      else throw std::runtime_error("invalid arena visibility");
    } else if (option=="--prior" && std::string(argv[i+1])=="none") no_prior=true;
    else if (option=="--prior") {
      cfg.prior=load_opening_prior(argv[i+1]);
      cfg.prior_hash=arena_number(cfg.prior->fingerprint);
    } else throw std::runtime_error("unsupported arena option");
  }
  const auto observation=match_observation_config(read_text(argv[5]),cfg.rules,cfg.visibility);
  cfg.observation_hash=fnv1a(observation.data(),observation.size());
  expect_value(cfg.samples.empty() || cfg.visibility==IdentityVisibility::OwnAndPublic,
               "JQARENA1 samples require --visibility own");
  // A prior-capable policy silently plays a different (passive) game without its prior.
  const bool wants=std::any_of(cfg.policies.begin(),cfg.policies.end(),[](auto p){return p.human_prior;}) ||
                   (cfg.candidate_policy && cfg.candidate_policy->human_prior);
  expect_value(!wants || cfg.prior || no_prior,"policy uses the opening prior: pass --prior FILE or --prior none");
  expect_value(!(no_prior && cfg.prior),"--prior none conflicts with a prior file");
  if (cfg.candidate) {
    expect_value(std::all_of(cfg.names.begin(),cfg.names.end(),[&](const auto& name){return name==cfg.names[0];}),
                 "candidate pairing requires one baseline policy");
    expect_value(count<=max_games/kSeats,"arena paired game range overflow");
    cfg.games*=kSeats;
  }
  return cfg;
}

// Histories agree across seats for a given history mode. Policies lacking
// evidence have no history; live and certified settlement remain distinct.
inline size_t arena_history_slot(SimulationPolicy mode) {
  if (!mode.flag_route_evidence) return 0;
  return mode.live_belief ? 3 : mode.certified_flag ? 2 : 1;
}

struct ArenaHistories {
  std::array<std::optional<DecisionHistory>,4> values;

  void add(const State& start,SimulationPolicy mode,const Rules& rules) {
    auto& history=values[arena_history_slot(mode)];
    if (!history && mode.flag_route_evidence) history.emplace(start,mode,rules);
  }
  const DecisionHistory* at(SimulationPolicy mode) const {
    const auto& history=values[arena_history_slot(mode)];
    return history ? &*history : nullptr;
  }
  void advance(const State& before,const State& after,const StepInfo& event,const Rules& rules) {
    for (auto& history:values) if (history) history->advance(before,after,event,rules);
  }
};

inline State arena_start(const SelfplayArena& cfg,uint64_t seed,size_t opening_index) {
  Rng layout_rng(seed);
  ArenaOpening opening;
  for (auto& layout:opening.layouts) generate_layout(layout,layout_rng);
  if (!cfg.openings.empty()) opening=cfg.openings[opening_index%cfg.openings.size()];
  const int first=cfg.rules.random_first_seat ? int(layout_rng.below(kSeats)) : 0;
  State state;
  init_state(state,opening.layouts,first,cfg.rules);
  return state;
}

inline std::string arena_result(const SelfplayArena& cfg,size_t index,uint64_t seed,int first,
                                int candidate,const State& state) {
  std::ostringstream out;
  out << "{\"index\":" << index << ",\"seed\":\"" << seed << "\",\"first\":" << first << ",\"policies\":[";
  for (int seat=0;seat<kSeats;++seat) {
    if (seat) out << ',';
    out << quote_json(seat==candidate ? *cfg.candidate : cfg.names[seat]);
  }
  out << "],\"candidate_seat\":" << candidate << ",\"plies\":" << state.ply
      << ",\"result\":" << int(state.result)
      << ",\"truncated\":" << (state.result==Result::Truncated ? "true" : "false") << '}';
  return out.str();
}

inline Move arena_action(const Observation& view,const SelfplayArena& cfg,SimulationPolicy mode,
                         const ArenaHistories& history,Rng& rng,std::vector<char>* samples) {
  const auto* prior=cfg.prior ? &cfg.prior->weights : nullptr;
  const auto scorer=game_scorer(view,cfg.rules,mode,history.at(mode),prior);
  Move move;
  expect_value(scorer.choose(rng,move),"no arena action");
  if (samples) {
    if (mode.live_belief) arena_sample(*samples,scorer,move);
    else arena_sample(*samples,game_scorer(view,cfg.rules,cfg.baseline,history.at(cfg.baseline),prior),move);
  }
  return move;
}

inline std::string arena_game(const SelfplayArena& cfg,size_t index,
                              std::vector<State>* full_positions=nullptr) {
  if (full_positions)
    expect_value(cfg.visibility==IdentityVisibility::AllIdentities,"truth sampling requires full visibility");
  const size_t opening=cfg.candidate ? index/kSeats : index;
  const uint64_t seed=cfg.first_seed+opening;
  const int candidate=cfg.candidate ? int(index%kSeats) : kNone;
  auto policies=cfg.policies;
  if (candidate!=kNone) policies[candidate]=*cfg.candidate_policy;
  State state=arena_start(cfg,seed,opening);
  const int first=state.to_move;
  Rng rng(mix_seed(seed,1));
  ArenaHistories history;
  bool tracks_history=!cfg.samples.empty();
  for (const auto mode:policies) {
    history.add(state,mode,cfg.rules);
    tracks_history |= mode.flag_route_evidence;
  }
  std::vector<char> samples;
  const bool recording=!cfg.samples.empty();
  if (recording) history.add(state,cfg.baseline,cfg.rules);
  while (state.result==Result::Ongoing) {
    if (full_positions) full_positions->push_back(state);
    const auto view=observe(state,state.to_move,cfg.visibility);
    const Move move=arena_action(view,cfg,policies[view.turn],history,rng,recording ? &samples : nullptr);
    expect_value(is_legal(state,move),"invalid arena action");
    State before;
    if (tracks_history) before=state;
    const auto event=step(state,move,cfg.rules);
    if (tracks_history) history.advance(before,state,event,cfg.rules);
  }
  if (recording)
    write_arena_samples(cfg.samples/(std::to_string(index)+".jqas"),samples,cfg.rule_hash,
                        cfg.observation_hash,cfg.prior_hash,state.ply,state.result);
  return arena_result(cfg,index,seed,first,candidate,state);
}

inline void selfplay_arena(int argc,char** argv) {
  const auto cfg=arena_arguments(argc,argv);
  if (!cfg.samples.empty())
    expect_value(std::filesystem::create_directory(cfg.samples),"arena sample directory already exists");
  std::vector<std::string> results(cfg.games);
  std::atomic<size_t> next{0};
  std::atomic<bool> failed{false};
  std::vector<std::future<void>> workers;
  for (size_t i=0;i<cfg.threads;++i) {
    workers.push_back(std::async(std::launch::async,[&] {
      try {
        while (!failed.load()) {
          const auto index=next.fetch_add(1);
          if (index>=results.size()) break;
          results[index]=arena_game(cfg,index);
        }
      } catch (...) {
        failed.store(true);
        throw;
      }
    }));
  }
  for (auto& worker:workers) worker.get();
  for (const auto& result:results) std::cout << result << '\n';
  expect_value(bool(std::cout),"arena results write failed");
}
}
