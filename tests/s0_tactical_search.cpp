#include "full_information_fixtures.h"
#include "../sim/tactical_search.h"
#include <chrono>
#include <iomanip>
#include <numeric>

namespace {
using namespace c5;
using jq::tactical::analyze;
using jq::tactical::Analysis;

struct Checks {
  int oracle_cases=0, win_claims=0, loss_claims=0, zero_values=0;
  uint64_t checked_replies=0;
};

// Independent unpruned refutation: probe every candidate response in core
// move order, with no search table or score from the implementation.
bool no_refutation(const State& state,const Rules& rules,int winner,int depth,
                   uint64_t& replies,const Move* forced=nullptr) {
  if (state.result!=Result::Ongoing)
    return state.result==(winner==0 ? Result::Team0Wins : Result::Team1Wins);
  if (depth==0) return false;
  std::vector<Move> moves;
  legal_moves(state,moves);
  expect_value(!moves.empty(),"refutation test reached an unsettled immobile seat");
  const bool universal=team_of(state.to_move,state.match)!=winner;
  bool proof=universal;
  for (auto move : moves) {
    if (forced && !(move==*forced)) continue;
    auto child=state;
    step(child,move,rules);
    if (universal) ++replies;
    const bool verified=no_refutation(child,rules,winner,depth-1,replies);
    if (universal) proof=proof && verified;
    else if (verified) return true;
  }
  return proof;
}

void check_claim(const State& root,const Rules& rules,const Analysis& result,Checks& tests) {
  if (result.value==0) {
    ++tests.zero_values;
    return;
  }
  const int winner=result.value>0 ? 0 : 1;
  const bool winning=team_of(root.to_move,root.match)==winner;
  expect_value(result.proof_nodes>0 && result.move && result.terminal_distance,
               "nonterminal result lacks completed proof");
  expect_value(no_refutation(root,rules,winner,*result.terminal_distance,tests.checked_replies,
                             winning ? &*result.move : nullptr),"independent refutation found a false proof");
  if (winning) ++tests.win_claims;
  else ++tests.loss_claims;
}

void compare(const State& state,const Rules& rules,Checks& tests) {
  const auto count=static_cast<int>(std::count(std::begin(state.alive),std::end(state.alive),true));
  expect_value(count<=oracle_pieces,"S0 oracle fixture exceeds the oracle scope");
  const auto exact=EndgameSolver(rules).solve(state);
  const int enough=exact.value!=0 ? exact.distance : (count+1)*rules.no_progress_limit;
  const auto bounded=analyze(state,rules,{enough,2000000});
  expect_value(!bounded.budget_exhausted && bounded.value==exact.value && bounded.move &&
               bounded.terminal_distance==exact.distance &&
               std::find(exact.optimal.begin(),exact.optimal.end(),*bounded.move)!=exact.optimal.end(),
               "S0 value, distance or selected move differed from oracle");
  ++tests.oracle_cases;
  check_claim(state,rules,bounded,tests);
}

void compare_existing(const Rules& profile,Checks& tests) {
  for (int clock : {1,4}) compare(known_win(),oracle_rules(profile,clock),tests);
  for (int clock : {2,4}) compare(known_loss(),oracle_rules(profile,clock),tests);
  for (int clock : {1,4}) compare(known_draw(),oracle_rules(profile,clock),tests);
  auto native=known_win();
  native.no_progress=profile.no_progress_limit-1;
  compare(native,profile,tests);
  auto visible=known_win();
  put(visible,2,0,point(2,4,2),Engineer);
  visible.flag_revealed[1]=true;
  compare(visible,oracle_rules(profile,1),tests);
  for (int seat : {0,3}) {
    auto root=two_flags(seat);
    const int enemy=(seat+1)%kSeats;
    put(root,seat,1,point(enemy,4,2),Corps);
    put(root,enemy,1,point(enemy,3,1),Bomb);
    compare(root,oracle_rules(profile,3),tests);
    step(root,{static_cast<uint8_t>(point(enemy,4,2)),static_cast<uint8_t>(point(enemy,4,1))},
         oracle_rules(profile,3));
    compare(root,oracle_rules(profile,3),tests);
  }
  for (const auto& ranks : {std::array<int,2>{Engineer,Mine},{Regiment,Mine},{Bomb,Marshal},
                            {Regiment,Regiment},{Corps,Division},{Company,Regiment}}) {
    auto state=empty_position(MatchKind::SouthNorth);
    put(state,0,0,point(0,5,1),Flag);
    put(state,2,0,point(2,5,1),Flag);
    put(state,0,1,point(2,4,0),ranks[0]);
    put(state,2,1,point(2,4,1),ranks[1]);
    put(state,0,2,point(0,0,0),Platoon);
    put(state,2,2,point(2,0,0),Platoon);
    compare(state,oracle_rules(profile,1),tests);
  }
}

void controls(const Rules& profile,Checks& tests) {
  const auto rules=oracle_rules(profile,3);
  const auto root=known_loss();
  const auto shallow=analyze(root,rules,{1,20000});
  const auto deeper=analyze(root,rules,{2,20000});
  expect_value(shallow.value==0 && shallow.depth==1 && deeper.value==-1 && deeper.depth==2,
               "S0 horizon did not distinguish unknown from forced loss");
  check_claim(root,rules,deeper,tests);
  const auto budget=deeper.nodes-1;
  const auto partial=analyze(root,rules,{2,budget});
  const auto repeat=analyze(root,rules,{2,budget});
  expect_value(partial.value==0 && partial.depth==1 && partial.move==shallow.move &&
               partial.nodes==budget && partial.budget_exhausted && partial.move==repeat.move &&
               partial.nodes==repeat.nodes && partial.proof_nodes==repeat.proof_nodes &&
               partial.replies_checked==repeat.replies_checked && partial.table_hits==repeat.table_hits,
               "budget did not retain the last completely verified depth deterministically");
  const auto zero=analyze(root,rules,{2,0});
  expect_value(zero.nodes==0 && zero.depth==0 && !zero.move && zero.budget_exhausted,
               "zero-node budget visited a node");

  auto capped=rules;
  capped.truncation_cap=1;
  const auto cutoff=analyze(known_draw(),capped,{2,20000});
  expect_value(cutoff.value==0 && !cutoff.terminal_distance,"ply cap asserted a terminal proof");
  auto draw_first=oracle_rules(profile,1);
  draw_first.draw_before_win=true;
  draw_first.reset_on_capture_only=true;
  compare(known_win(),draw_first,tests);

  // All four seats move. Clockwise order changes which enemy can make the capture.
  auto turn=two_flags();
  put(turn,0,1,point(1,1,3),Platoon);
  put(turn,1,1,point(0,4,1),Marshal);
  put(turn,2,0,point(1,3,4),Company);
  put(turn,3,0,point(3,0,4),Platoon);
  compare(turn,rules,tests);
  auto cw=rules;
  cw.ccw=false;
  compare(turn,cw,tests);
  auto three=known_loss();
  put(three,3,0,point(3,0,4),Platoon);
  expect_value(analyze(three,rules,{2,20000}).value==-1 &&
               analyze(three,cw,{2,20000}).value==0,"actual seat order did not shift the two-ply proof");

  auto exhausted=two_flags();
  const int from=point(1,4,2), to=point(1,4,3);
  put(exhausted,0,1,from,Marshal);
  put(exhausted,1,1,to,Engineer);
  const Move capture{static_cast<uint8_t>(from),static_cast<uint8_t>(to)};
  auto after=exhausted;
  expect_value(is_legal(after,capture) &&
               step(after,capture,profile).exit_reason[1]==ExitReason::MovablePiecesExhausted &&
               after.result==Result::Team0Wins,"missing referee exhaustion control");
  const auto finish=analyze(exhausted,profile,{1,20000});
  expect_value(finish.value==1 && finish.terminal_distance==1,"S0 missed a win by exhausted movers");
  check_claim(exhausted,profile,finish,tests);
}

State synthetic_midgame(int shape) {
  auto state=empty_position();
  state.to_move=static_cast<int8_t>(shape);
  const int rows[]{5,5,4,3,2,0,0,1};
  const int cols[]{1,3,2,0,4,0,3,4};
  const int ranks[]{Flag,Mine,Mine,Bomb,Marshal,Engineer,Division,Company};
  for (int seat=0;seat<kSeats;++seat)
    for (int i=0;i<8-seat%2;++i) {
      const int offset=(shape+seat)%2;
      int node=point(seat,rows[i],offset ? 4-cols[i] : cols[i]);
      if (i==5 && shape==1) node=point((seat+1)%kSeats,3,3);
      if (i==5 && shape==2) node=point((seat+1)%kSeats,4,1);
      put(state,seat,i,node,ranks[i]);
    }
  std::vector<Move> moves;
  legal_moves(state,moves);
  expect_value(std::count(std::begin(state.alive),std::end(state.alive),true)==30 &&
               !moves.empty(),"bad 30-piece synthetic fixture");
  return state;
}

void benchmark(const Rules& rules) {
  constexpr int count=3, repeats=7;
  using Clock=std::chrono::steady_clock;
  std::cout << std::fixed << std::setprecision(3);
  for (int depth=1;depth<=8;++depth) {
    // The initial 2M-node run stopped at seven completed plies in case 0.
    const uint64_t budget=depth==8 ? 12000000 : 2000000;
    std::vector<double> times;
    uint64_t total=0, hits=0;
    size_t peak=0;
    std::cout << "BENCH depth=" << depth << " budget=" << budget;
    for (int shape=0;shape<count;++shape) {
      const auto root=synthetic_midgame(shape);
      const auto first=analyze(root,rules,{depth,budget});
      Checks independently_checked;
      check_claim(root,rules,first,independently_checked);
      std::cout << " case" << shape << "_nodes=" << first.nodes
                << " case" << shape << "_reached=" << first.depth
                << " case" << shape << "_value=" << first.value
                << " case" << shape << "_capped=" << first.budget_exhausted
                << " case" << shape << "_replies=" << independently_checked.checked_replies;
      for (int repeat=0;repeat<repeats;++repeat) {
        const auto start=Clock::now();
        const auto result=analyze(root,rules,{depth,budget});
        times.push_back(std::chrono::duration<double,std::milli>(Clock::now()-start).count());
        expect_value(first.nodes==result.nodes && first.depth==result.depth && first.move==result.move &&
                     first.value==result.value && first.table_hits==result.table_hits &&
                     first.replies_checked==result.replies_checked && first.proof_nodes==result.proof_nodes,
                     "benchmark was not deterministic");
        total+=result.nodes;
        hits+=result.table_hits;
        peak=std::max(peak,result.table_peak_bytes);
      }
    }
    const double ms=std::accumulate(times.begin(),times.end(),0.0);
    std::sort(times.begin(),times.end());
    std::cout << " p50_ms=" << times[(times.size()-1)/2]
              << " p95_ms=" << times[(95*times.size()+99)/100-1]
              << " nodes_per_second=" << static_cast<double>(total)*1000/ms
              << " table_peak_bytes=" << peak << " table_hits=" << hits << '\n';
  }
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==2 || (argc==3 && std::string(argv[2])=="--benchmark"),"usage: s0_tactical_search RULES [--benchmark]");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error),"invalid S0 rules");
    Checks tests;
    compare_existing(rules,tests);
    controls(rules,tests);
    expect_value(tests.win_claims>0 && tests.loss_claims>0 && tests.zero_values>0 &&
                 tests.checked_replies>0,"S0 fixture suite lacks proof/refutation coverage");
    std::cout << "PASS oracle_cases=" << tests.oracle_cases << " wins_checked=" << tests.win_claims
              << " losses_checked=" << tests.loss_claims << " zero_values=" << tests.zero_values
              << " independent_replies=" << tests.checked_replies << " false_proofs=0\n";
    if (argc==3) benchmark(rules);
    return 0;
  } catch (const std::exception& error) {
    std::cerr << "S0 FAIL: " << error.what() << '\n';
    return 1;
  }
}
