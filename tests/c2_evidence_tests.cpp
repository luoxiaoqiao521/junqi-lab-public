#include "../sim/decision.h"
#include "../sim/opening_prior_file.h"
#include "../core/layout.h"
#include "single_rules_cases.h"
#include <chrono>
#include <iostream>
#define NOMINMAX
#include <windows.h>
#include <psapi.h>

using namespace jq;

namespace {
struct TestOpening {
  int8_t layout[kSeats][kPiecesPerSeat]{};
  explicit TestOpening(uint64_t seed) {
    Rng rng(seed);
    for (auto& row:layout) generate_layout(row,rng);
  }
  State start(int first, const Rules& rules) const {
    State state;
    init_state(state,layout,first,rules);
    return state;
  }
  void swap_ranks(int seat) {
    auto& row=layout[seat];
    for (int a=0;a<kPiecesPerSeat;++a) for (int b=a+1;b<kPiecesPerSeat;++b) {
      if (row[a]<Platoon || row[b]<Platoon || row[a]==row[b]) continue;
      std::swap(row[a],row[b]);
      if (valid_layout(row)) return;
      std::swap(row[a],row[b]);
    }
    throw std::runtime_error("could not build distinct private assignment");
  }
};

struct PublicGame {
  State state;
  PublicReplyHistory history;
  explicit PublicGame(const State& start):state(start),history(start,true) {}
  void apply(Move move, const Rules& rules) {
    const auto before=state;
    const auto event=step(state,move,rules);
    history.advance(before,state,event,rules);
  }
};

void compare_roots(const PublicGame& x,const PublicGame& y,int viewer,const Rules& rules,uint64_t seed,
                   SimulationPolicy mode,const OpeningPrior* prior) {
  const auto a=observe(x.state,viewer), b=observe(y.state,viewer);
  expect_value(same_observation(a,b),"paired player observation changed");
  const auto& left=x.history.marks();
  const auto& right=y.history.marks();
  expect_value(left.ranks==right.ranks && left.moved==right.moved && left.origin==right.origin &&
               x.history.last_moves()==y.history.last_moves(),"paired public history changed");
  const DecisionScorer p(a,rules,mode,&left,prior);
  const DecisionScorer q(b,rules,mode,&right,prior);
  std::vector<Move> legal;
  gen_moves(a,viewer,legal);
  for (const auto m:legal) {
    const auto pa=p.score(m), qa=q.score(m);
    expect_value(pa.objective==qa.objective && pa.position==qa.position && pa.exposure==qa.exposure,
                 "hidden swap changed a score component");
  }
  auto filtered=legal, other=legal;
  expect_value(p.candidates(filtered)==q.candidates(other) && filtered==other,
               "hidden swap changed ordered eligible candidates");
  Rng rp(seed),rq(seed);
  Move mp,mq;
  expect_value(p.choose(rp,mp) && q.choose(rq,mq) && mp==mq,"hidden swap changed the selected move");
}

int isolated_pair(const State& original,const State& alternate,int viewer,const Rules& rules,uint64_t seed,
                  SimulationPolicy mode,const OpeningPrior* prior) {
  PublicGame x(original), y(alternate);
  int roots=0;
  for (int i=0;i<=8;++i) {
    expect_value(same_observation(observe(x.state,kNone),observe(y.state,kNone)),"paired prefix diverged");
    if (x.state.to_move==viewer) {
      compare_roots(x,y,viewer,rules,mix_seed(seed,static_cast<uint64_t>(i)),mode,prior);
      ++roots;
    }
    if (i==8) break;
    std::vector<Move> legal;
    legal_moves(x.state,legal);
    const auto it=std::find_if(legal.begin(),legal.end(),[&](Move m) {
      return x.state.seat_at[m.to]<0 && is_legal(y.state,m);
    });
    expect_value(it!=legal.end(),"missing common quiet prefix");
    x.apply(*it,rules);
    y.apply(*it,rules);
  }
  expect_value(roots>=2,"missing post-opening isolation root");
  return roots;
}

void isolation(const Rules& rules,SimulationPolicy mode=simulation_policy("A00"),const OpeningPrior* prior=nullptr) {
  int roots=0;
  for (uint64_t n=0;n<16;++n) {
    const int viewer=static_cast<int>(n%kSeats);
    const TestOpening opening(12062200+n);
    const auto original=opening.start(viewer,rules);
    for (const int seat:{viewer^1,viewer^2,viewer^3,viewer}) {
      auto changed=opening;
      changed.swap_ranks(seat);
      const auto alternate=changed.start(viewer,rules);
      if (seat==viewer)
        expect_value(!same_observation(observe(original,viewer),observe(alternate,viewer)),"own-rank control is vacuous");
      else
        roots+=isolated_pair(original,alternate,viewer,rules,12062200+n,mode,prior);
    }
  }
  std::cout<<"PASS isolation left_enemy=16/16 ally=16/16 right_enemy=16/16 own_positive=16/16 roots="<<roots<<'\n';
}

void contact_cases(const Rules& rules) {
  auto state=single_case_state();
  const auto& board=Board::get();
  const int origin=board.seat_node(0,5,2);
  place_single_case_piece(state,1,origin,Platoon);
  std::vector<Move> all;
  legal_moves(state,all);
  expect_value(all.size()==2,"fixture requires two legal exits");
  place_single_case_piece(state,26,all[0].to,Corps);
  place_single_case_piece(state,27,all[1].to,Division);
  const auto view=observe(state,0);
  std::vector<Move> occupied;
  gen_moves(view,0,occupied);
  expect_value(occupied==all,"fixture attacks differ from the two legal exits");
  OpeningMarks marks(view,false);
  marks.ranks[56]=1u<<Flag;
  for (const auto m:all) marks.ranks[m.to]=1u<<state.rank_at[m.to];
  const DecisionScorer scorer(view,rules,DecisionKind::FlagRouteEvidence,&marks);
  auto candidates=all;
  expect_value(scorer.candidates(candidates) && candidates==all,"forced list was changed or uncounted");
  Rng rng(8727);
  Move choice;
  expect_value(scorer.choose(rng,choice) && is_legal(state,choice),"forced list left no playable move");
  const DecisionScorer cost(view,rules,simulation_policy("A01"),&marks);
  expect_value(!cost.candidates(candidates) && candidates==all && cost.score(all.front()).exposure==-80,
               "cost-only policy vetoed a certain loss or changed its value");
  marks.ranks[all[1].to]|=1u<<Engineer;
  expect_value(!scorer.candidates(candidates) && candidates==std::vector<Move>{all[1]},
               "filter kept certain loss or removed ambiguous contact");
  for (const auto m:all)
    expect_value(compatible_rank_mask(view,marks,m.to)&(1u<<state.rank_at[m.to]),"hard mask excluded truth");
  expect_value(scorer.choose(rng,choice) && choice==all[1],"choice used a filtered contact");
  expect_value(scorer.score(all[1]).exposure==-28,"equal-stock collision score differs");
  for (const auto m:all) marks.ranks[m.to]=(1u<<Engineer)|(1u<<Bomb)|(1u<<Corps)|(1u<<Division);
  expect_value(scorer.score(all[1]).exposure==-26,"stock weighting or integer rounding differs");
  const FlagObjective frozen(view);
  const auto old=frozen.score(view,all[1],rules);
  const auto explicit_null=frozen.score(view,all[1],rules,nullptr);
  expect_value(old.exposure==unknown_contact_preference(Platoon) && old.objective==explicit_null.objective &&
               old.exposure==explicit_null.exposure && old.position==explicit_null.position,"null score changed");
  std::cout<<"PASS hard rank mask, certain loss exclusion, ambiguous contact, forced count, weighted score and null score\n";
}

using Clock=std::chrono::steady_clock;
double elapsed_us(Clock::time_point start) {
  return std::chrono::duration<double,std::micro>(Clock::now()-start).count();
}

std::pair<Move,double> timed_decision(const PublicGame& game, const Rules& rules, DecisionKind kind, uint64_t seed) {
  const auto start=Clock::now();
  const auto view=observe(game.state,game.state.to_move);
  const DecisionScorer scorer(view,rules,kind,&game.history.marks());
  Move move;
  Rng rng(seed);
  expect_value(scorer.choose(rng,move),"timed policy had no move");
  return {move,elapsed_us(start)};
}

void print_percentiles(const char* name, std::vector<double>& times) {
  std::sort(times.begin(),times.end());
  const auto n=times.size();
  expect_value(n>0,"no latency samples");
  std::cout<<name<<" n="<<n<<" p50_us="<<times[(n+1)/2-1]<<" p95_us="<<times[(95*n+99)/100-1]<<'\n';
}

void latency(const Rules& rules) {
  std::vector<double> legacy, evidence, tracking, evidence_with_tracking;
  for (uint64_t seed=12062300;seed<12062308;++seed) {
    PublicGame game(TestOpening(seed).start(static_cast<int>(seed%kSeats),rules));
    double previous_update=0;
    while (game.state.result==Result::Ongoing && game.state.ply<400) {
      const auto rng=mix_seed(seed,static_cast<uint64_t>(game.state.ply));
      Move control;
      auto old=[&] {
        const auto [move,time]=timed_decision(game,rules,DecisionKind::FlagRoute,rng);
        legacy.push_back(time);
        control=move;
      };
      auto candidate=[&] {
        const auto [move,time]=timed_decision(game,rules,DecisionKind::FlagRouteEvidence,rng);
        expect_value(is_legal(game.state,move),"timed evidence move was illegal");
        evidence.push_back(time);
        evidence_with_tracking.push_back(time+previous_update);
      };
      if (game.state.ply%2) { candidate(); old(); }
      else { old(); candidate(); }
      const auto before=game.state;
      const auto event=step(game.state,control,rules);
      const auto start=Clock::now();
      game.history.advance(before,game.state,event,rules);
      previous_update=elapsed_us(start);
      tracking.push_back(previous_update);
    }
  }
  print_percentiles("flag-route",legacy);
  print_percentiles("flag-route-evidence",evidence);
  print_percentiles("history-update",tracking);
  print_percentiles("flag-route-evidence-with-previous-update",evidence_with_tracking);
}

void origin_and_prior(const Rules& rules,const OpeningPrior& prior) {
  const auto& board=Board::get();
  auto state=single_case_state();
  state.ply=0;
  const int origin=board.seat_node(0,4,2);
  place_single_case_piece(state,1,origin,Platoon);
  PublicGame game(state);
  std::vector<Move> legal;
  legal_moves(state,legal);
  const auto quiet=std::find_if(legal.begin(),legal.end(),[&](Move m){return state.seat_at[m.to]<0;});
  expect_value(quiet!=legal.end(),"origin fixture lacks a quiet move");
  const auto move=*quiet;
  expect_value(game.history.marks().origin[origin]==origin,"origin opening cell differed");
  game.apply(move,rules);
  expect_value(game.history.marks().origin[move.to]==origin && game.history.marks().origin[move.from]==0,
               "quiet move did not preserve and clear origins");
  const auto after=observe(game.state,kNone);
  auto changed=game.history.marks();
  changed.origin[move.to]=move.to;
  expect_value(changed.origin!=game.history.marks().origin,"origin positive control was not detected");
  for (const auto outcome:{Outcome::AttackerWins,Outcome::DefenderWins,Outcome::BothRemoved}) {
    OpeningMarks marks(observe(state,kNone),true);
    marks.origin[move.to]=move.to;
    auto view=after;
    if (outcome==Outcome::BothRemoved) view.seats[move.to]=kNone;
    marks.advance(move,outcome,view);
    const int expected=outcome==Outcome::AttackerWins ? origin : outcome==Outcome::DefenderWins ? move.to : 0;
    expect_value(marks.origin[move.to]==expected && marks.origin[move.from]==0,"collision origin transfer differed");
  }
  auto cleared=game.state;
  cleared.seat_at[move.to]=kNone;
  cleared.rank_at[move.to]=jq::Unknown;
  game.history.after_control(cleared);
  expect_value(game.history.marks().origin[move.to]==0,"public control left a stale origin");
  const unsigned mask=(1u<<Engineer)|(1u<<Platoon);
  const auto p=prior.conditioned(origin,mask);
  expect_value(std::abs(p[Engineer]+p[Platoon]-1)<1e-12,"opening probabilities did not normalize");
  for (int rank=Flag;rank<RankCount;++rank)
    expect_value((mask&(1u<<rank)) ? p[rank]>0 : p[rank]==0,"opening support differs from the mask");
  bool rejected=false;
  try { prior.conditioned(origin,mask|(1u<<Flag)); }
  catch (const std::runtime_error&) { rejected=true; }
  expect_value(rejected,"opening model accepted a rank impossible at its source");
  std::cout<<"PASS origin initialization, quiet/collision propagation, positive control and conditioned support\n";
}

void factorial_latency(const Rules& rules,const OpeningPrior& prior) {
  const std::array<const char*,4> names{"A00","A10","A01","A11"};
  std::array<std::vector<double>,4> times;
  std::vector<double> tracking;
  for (uint64_t seed=12062300;seed<12062308;++seed) {
    PublicGame game(TestOpening(seed).start(static_cast<int>(seed%kSeats),rules));
    while (game.state.result==Result::Ongoing && game.state.ply<400) {
      const auto rng=mix_seed(seed,static_cast<uint64_t>(game.state.ply));
      Move control;
      for (size_t j=0;j<names.size();++j) {
        const size_t arm=(j+static_cast<unsigned>(game.state.ply))%names.size();
        const auto mode=simulation_policy(names[arm]);
        const auto start=Clock::now();
        const auto view=observe(game.state,game.state.to_move);
        DecisionScorer scorer(view,rules,mode,&game.history.marks(),&prior);
        Rng stream(rng);
        Move choice;
        expect_value(scorer.choose(stream,choice),"factorial latency has no move");
        times[arm].push_back(elapsed_us(start));
        if (arm==0) control=choice;
      }
      const auto before=game.state;
      const auto event=step(game.state,control,rules);
      const auto start=Clock::now();
      game.history.advance(before,game.state,event,rules);
      tracking.push_back(elapsed_us(start));
    }
  }
  for (size_t i=0;i<names.size();++i) print_percentiles(names[i],times[i]);
  print_percentiles("public-history-update",tracking);
}
}

int main(int argc, char** argv) {
  try {
    expect_value(argc==2 || (argc==3 && std::string(argv[2])=="--latency") || argc==4,
                 "usage: c2_evidence_tests RULES [--latency | --factorial PRIOR | --factorial-latency PRIOR]");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error),"invalid C2 fixture rules");
    if (argc==4) {
      const auto start=Clock::now();
      const auto prior=load_opening_prior(argv[3]);
      const auto us=elapsed_us(start);
      if (std::string(argv[2])=="--factorial") {
        origin_and_prior(rules,prior->weights);
        for (const auto* name:{"A00","A10","A01","A11"}) {
          std::cout<<name<<' ';
          isolation(rules,simulation_policy(name),&prior->weights);
        }
      } else {
        expect_value(std::string(argv[2])=="--factorial-latency","unknown factorial mode");
        factorial_latency(rules,prior->weights);
        PROCESS_MEMORY_COUNTERS memory{};
        expect_value(bool(K32GetProcessMemoryInfo(GetCurrentProcess(),&memory,static_cast<DWORD>(sizeof memory))),
                     "could not measure peak working set");
        std::cout<<"prior_load_us="<<us<<" prior_weight_bytes="<<sizeof(OpeningPrior)
                 <<" peak_working_set_bytes="<<memory.PeakWorkingSetSize<<'\n';
      }
    } else if (argc==3) latency(rules);
    else {
      contact_cases(rules);
      isolation(rules);
    }
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
