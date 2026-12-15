#include "../../sim/v5_search.h"
#include <chrono>
#include <iostream>
#include <type_traits>
#include <unordered_set>
#ifdef CS1_PROFILE
#include "profile.h"
#endif

uint64_t allocations=0;

namespace {
using namespace jq;
Rules load_rules(const char* path) {
  Rules rules;
  std::string error;
  if (!parse_rules(read_text(path),rules,error)) throw std::runtime_error(error);
  return rules;
}

void opening(State& s,const std::string& library,uint64_t seed,const Rules& rules,MatchKind match) {
  const auto d=v5::deal(library,seed,rules);
  init_state(s,d.ranks,match==MatchKind::FourSeats ? d.first : d.first&2,rules,match);
}

Move random_move(const State& s,Rng& rng,uint64_t* ordered=nullptr) {
  std::vector<Move> moves;
  legal_moves(s,moves);
  expect_value(!moves.empty(),"no move at a live decision");
  if (ordered) *ordered=fnv1a(moves.data(),moves.size()*sizeof(Move),mix_seed(*ordered,moves.size()));
  auto end=moves.end();
  if (rng.below(2)) {
    const auto captures=std::partition(moves.begin(),end,[&](Move m){ return s.seat_at[m.to]!=kNone; });
    if (captures!=moves.begin()) end=captures;
  }
  return moves[rng.below(uint32_t(end-moves.begin()))];
}

#ifdef CS1_CANDIDATE
void check_any(const State& s) {
  std::vector<Move> moves;
  for (int seat=0;seat<kSeats;++seat) {
    gen_moves(StateView{s},seat,moves);
    expect_value(has_legal_move(StateView{s},seat)==!moves.empty(),"seat availability differs from gen_moves");
  }
}
#endif

void differential(const v5::Config& cfg,const char* path) {
  static_assert(std::is_trivially_copyable_v<State> && std::has_unique_object_representations_v<StepInfo>);
  const auto standard=load_rules("config/ruleset.json");
  auto involved=standard;
  involved.check_involved_no_move=true;
  const Rules profiles[]={load_rules("config/ruleset-selfplay-cw.json"),standard,
                          load_rules("config/ruleset-selfplay-cw-v2.json"),involved};
  std::ofstream trace(path,std::ios::binary);
  trace.exceptions(std::ios::badbit|std::ios::failbit);
  std::unordered_set<uint64_t> seen;
  int samples=0, games=0, skipped=0, exhausted=0, blocked=0, flags=0, revealed=0;
  uint64_t total=0, ordered=0, skip_seed=0, exhausted_seed=0;
  int skip_ply=0, exhausted_ply=0;
  while (samples<200000) {
    const uint64_t seed=62000001+games;
    const auto& rules=profiles[games%4];
    const auto match=games%12>=8 ? MatchKind::SouthNorth : MatchKind::FourSeats;
    ++games;
    Rng rng(mix_seed(seed,2));
    State s;
    opening(s,cfg.library,seed,rules,match);  // init_state zeroes padding too
    while (samples<200000 && s.result==Result::Ongoing) {
      expect_value(seen.insert(state_hash(s)).second,"repeated differential state");
#ifdef CS1_CANDIDATE
      check_any(s);
#endif
      const auto m=random_move(s,rng,&ordered);
      const auto before=allocations;
      const auto info=step(s,m,rules);
      total+=allocations-before;
      trace.write(reinterpret_cast<const char*>(&s),sizeof(s));
      trace.write(reinterpret_cast<const char*>(&info),sizeof(info));
      ++samples;
      if (!skipped && info.skipped_mask) { skip_seed=seed; skip_ply=s.ply; }
      skipped+=info.skipped_mask!=0;
      revealed+=info.revealed_mask!=0;
      for (const auto exit:info.exit_reason) {
        if (!exhausted && exit==ExitReason::MovablePiecesExhausted) { exhausted_seed=seed; exhausted_ply=s.ply; }
        exhausted+=exit==ExitReason::MovablePiecesExhausted;
        blocked+=exit==ExitReason::NoLegalMove;
        flags+=exit==ExitReason::FlagRemoved;
      }
    }
  }
  trace.close();
  std::cout << "{\"states\":" << samples << ",\"record_bytes\":" << sizeof(State)+sizeof(StepInfo)
            << ",\"move_order\":" << ordered << ",\"first_skip\":[" << skip_seed << ',' << skip_ply << ']'
            << ",\"first_exhausted\":[" << exhausted_seed << ',' << exhausted_ply << ']'
            << ",\"games\":" << games << ",\"allocations\":" << total << ",\"skipped\":" << skipped
            << ",\"exhausted\":" << exhausted << ",\"no_legal_move\":" << blocked
            << ",\"flags\":" << flags << ",\"revealed\":" << revealed << "}\n";
}

void search(const v5::Config& cfg,int count) {
  const auto rules=load_rules("config/ruleset-selfplay-cw.json");
  const auto visibility=validate_observation(read_text("config/observation-full.json"),rules);
  expect_value(rules.eliminate_exhausted_movers && visibility==IdentityVisibility::AllIdentities &&
               cfg.nodes==20000 && count>0 && count<=200,"invalid CS1 search configuration");
  std::vector<Observation> roots;
  uint64_t panel=0;
  for (uint64_t seed=61000001; int(roots.size())<count; ++seed) {
    State s;
    opening(s,cfg.library,seed,rules,MatchKind::FourSeats);
    Rng rng(mix_seed(seed,1));
    const int prefix=int(roots.size()*37%100);
    while (s.ply<prefix && s.result==Result::Ongoing) step(s,random_move(s,rng),rules);
    if (s.result!=Result::Ongoing) continue;
    panel=mix_seed(panel,state_hash(s));
    roots.push_back(observe(s,s.to_move,visibility));
  }
  std::vector<v5::Choice> choices(roots.size());
  v5::choose(roots.front(),rules,cfg);  // warm up table and distance initialization
#ifdef CS1_PROFILE
  cs1::whole=cs1::turn=cs1::lost={};
#endif
  const auto start=std::chrono::steady_clock::now();
  for (size_t i=0;i<roots.size();++i) choices[i]=v5::choose(roots[i],rules,cfg);
  const double seconds=std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
  std::cout << std::setprecision(17) << "{\"seconds\":" << seconds << ",\"rules_hash\":" << rules_hash(rules);
#ifdef CS1_PROFILE
  cs1::report(std::cout);
#endif
  std::cout << ",\"panel\":" << panel << ",\"roots\":[";
  for (size_t i=0;i<roots.size();++i) {
    if (i) std::cout << ',';
    v5::root_json(std::cout,roots[i].ply,roots[i].turn,choices[i]);
  }
  std::cout << "]}\n";
}
}  // namespace

int main(int argc,char** argv) try {
  auto cfg=jq::v5::load("config/v5-search.json");
  cfg.nodes=20000;  // Historical CS1 comparison, independent of the current product budget.
  jq::expect_value(argc==3,"usage: probe search count | trace file");
  if (std::string_view(argv[1])=="trace") differential(cfg,argv[2]);
  else search(cfg,std::stoi(argv[2]));
  return 0;
} catch (const std::exception& error) {
  std::cerr << error.what() << '\n';
  return 1;
}
