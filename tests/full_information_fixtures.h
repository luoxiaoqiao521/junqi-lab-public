#pragma once
#include "../sim/review_geometry.h"
#include "../sim/review_endgame.h"
#include "single_rules_cases.h"
#include "../sim/config.h"
#include "../sim/decision.h"
#include "../core/layout.h"

namespace c5 {
using namespace jq;
using namespace jq::review_endgame;
using namespace jq::review_geometry;
inline State empty_position(MatchKind match=MatchKind::FourSeats) {
  State state{};
  state.match=match;
  std::fill(std::begin(state.id_at),std::end(state.id_at),int8_t(kNone));
  std::fill(std::begin(state.seat_at),std::end(state.seat_at),int8_t(kNone));
  std::fill(std::begin(state.rank_at),std::end(state.rank_at),int8_t(Unknown));
  std::fill(std::begin(state.rank_of),std::end(state.rank_of),int8_t(Unknown));
  std::fill(std::begin(state.out),std::end(state.out),true);
  return state;
}

inline void put(State& state,int seat,int slot,int square,int rank) {
  expect_value(participates(state.match,seat) && state.seat_at[square]==kNone &&
               !state.alive[seat*kPiecesPerSeat+slot],"invalid synthetic placement");
  state.out[seat]=false;
  place_single_case_piece(state,seat*kPiecesPerSeat+slot,square,rank);
}

inline int point(int seat,int row,int column) {return Board::get().seat_node(seat,row,column);}

inline State two_flags(int rotate=0) {
  auto state=empty_position();
  state.to_move=static_cast<int8_t>(rotate);
  const int enemy=(rotate+1)%kSeats;
  put(state,rotate,0,point(rotate,5,1),Flag);
  put(state,enemy,0,point(enemy,5,1),Flag);
  return state;
}

inline State known_win() {
  auto state=two_flags();
  put(state,0,1,point(1,4,1),Regiment);
  put(state,1,1,point(1,1,3),Platoon);
  return state;
}

inline State known_loss() {
  auto state=two_flags();
  put(state,0,1,point(1,1,3),Platoon);
  put(state,1,1,point(0,4,1),Marshal);
  return state;
}

inline State known_draw() {
  auto state=two_flags();
  put(state,0,1,point(0,4,2),Regiment);
  put(state,1,1,point(1,4,2),Regiment);
  return state;
}

inline Rules oracle_rules(Rules profile,int clock) {
  profile.no_progress_limit=clock;
  profile.eliminate_exhausted_movers=false;
  profile.check_involved_no_move=false;
  return profile;
}

inline std::vector<int> ranked_outcomes(const Solved& result) {
  std::vector<int> canonical;
  for (const auto item : result.moves)
    canonical.push_back((item.move.from*kNodes+item.move.to)*3+(item.value+1));
  std::sort(canonical.begin(),canonical.end());
  return canonical;
}

inline void equivalent(const Solved& expected,const Solved& actual) {
  expect_value(expected.value==actual.value && expected.distance==actual.distance &&
               ranked_outcomes(expected)==ranked_outcomes(actual) && expected.optimal.size()==actual.optimal.size() &&
               std::is_permutation(expected.optimal.begin(),expected.optimal.end(),actual.optimal.begin()),
               "oracle result changed with transpositions or move order");
}

inline void known_answers(const Rules& profile) {
  auto one=oracle_rules(profile,1);
  auto two=oracle_rules(profile,2);
  const auto winner=EndgameSolver(one).solve(known_win());
  const auto loser=EndgameSolver(two).solve(known_loss());
  const auto draw=EndgameSolver(one).solve(known_draw());
  const Move finish{static_cast<uint8_t>(point(1,4,1)),static_cast<uint8_t>(point(1,5,1))};
  expect_value(winner.value==1 && winner.distance==1 && winner.optimal==std::vector<Move>{finish},
               "one-ply flag win answer differs");
  expect_value(loser.value==-1 && loser.distance==2,"forced countercapture loss answer differs");
  expect_value(draw.value==0 && draw.distance==1 && draw.optimal.size()==draw.moves.size(),
               "one-ply quiet-limit draw answer differs");
  auto native=known_win();
  native.no_progress=profile.no_progress_limit-1;
  const auto official=EndgameSolver(profile).solve(native);
  expect_value(official.value==1 && official.distance==1 && official.optimal==winner.optimal,
               "full 70-ply profile counter differs from its one-remaining-quiet-ply control");
  std::cout << "PASS known answers: win=1 ply, loss=2 plies, draw=1 ply, native quiet limit "
            << profile.no_progress_limit << '\n';
}

inline void search_controls(const Rules& profile) {
  uint64_t hits=0;
  for (const auto& state : {known_win(),known_loss(),known_draw()}) {
    const auto rules=oracle_rules(profile,4);
    EndgameSolver normal(rules), uncached(rules,{false,false}), reversed(rules,{true,true});
    const auto expected=normal.solve(state);
    equivalent(expected,uncached.solve(state));
    equivalent(expected,reversed.solve(state));
    expect_value(uncached.table_peak()==0,"disabled transposition table allocated memory");
    hits+=normal.hits();
  }
  expect_value(hits>0,"transposition control found no real reuse");
  bool bounded=false;
  try {
    EndgameSolver capped(oracle_rules(profile,4),{true,false,1});
    capped.solve(known_draw());
  } catch (const Inconclusive&) {bounded=true;}
  auto oversized=known_draw();
  put(oversized,0,2,point(0,0,0),Platoon);
  put(oversized,2,0,point(2,0,0),Platoon);
  put(oversized,3,0,point(3,0,0),Platoon);
  bool refused=false;
  try {EndgameSolver(oracle_rules(profile,4)).solve(oversized);}
  catch (const std::invalid_argument&) {refused=true;}
  expect_value(bounded && refused,"oracle did not refuse incomplete or oversized search");
  std::cout << "PASS table on/off, forward/reverse, actual table hits=" << hits
            << ", unresolved budget and 7-piece guards\n";
}

inline void visibility_control(const Rules& rules,const std::string& full,const std::string& reveal) {
  const auto mode=validate_observation(full,rules);
  auto bright=rules;
  bright.marshal_reveals_flag=true;
  expect_value(mode==IdentityVisibility::AllIdentities &&
               validate_observation(reveal,bright)==IdentityVisibility::OwnAndPublic,
               "full and marshal flag reveal profiles were confused");
  auto state=known_win();
  put(state,2,0,point(2,4,2),Engineer);
  state.flag_revealed[1]=true;
  const auto clear=observe(state,0,mode);
  const auto hidden=observe(state,0);
  expect_value(clear.rank_at(point(2,4,2))==Engineer && clear.rank_at(point(1,1,3))==Platoon &&
               hidden.rank_at(point(2,4,2))==Unknown && hidden.rank_at(point(1,1,3))==Unknown &&
               hidden.rank_at(point(1,5,1))==Flag,"full disclosure or flag reveal projection differs");
  std::cout << "PASS full configuration exposes ally and enemy ranks, bright only reveals the public flag\n";
}

inline void geometry_control(const Rules& rules) {
  auto state=known_win();
  const auto visible=observe(state,0,IdentityVisibility::AllIdentities);
  const auto dark=observe(state,0);
  const int target=point(1,5,1), from=point(1,4,1);
  const Move flag_move{static_cast<uint8_t>(from),static_cast<uint8_t>(target)};
  expect_value(flag_distances(visible,rules)[1]==1 && flag_distances(dark,rules)[1]==unreachable &&
               threats(visible,rules).enemy_targets.test(target),"flag distance or known threat control failed");
  step(state,flag_move,rules);
  const auto after=observe(state,0,IdentityVisibility::AllIdentities);
  auto distances=flag_distances(after,rules);
  keep_captured_flags(visible,after,distances);
  expect_value(distances[1]==0 && !threats(after,rules).enemy_targets.test(target),
               "captured flag was misclassified as a distance regression");
  std::cout << "PASS route and threat controls for visible, concealed and captured flag\n";
}

inline void exchange_controls(const Rules& rules) {
  const int from=point(2,4,0), to=point(2,4,1);
  struct Exchange {int a,b; Outcome outcome; int score;};
  const Exchange cases[]{
    {Engineer,Mine,Outcome::AttackerWins,24},{Regiment,Mine,Outcome::DefenderWins,-80},
    {Bomb,Marshal,Outcome::BothRemoved,4},{Regiment,Regiment,Outcome::BothRemoved,4},
    {Corps,Division,Outcome::AttackerWins,24},{Company,Regiment,Outcome::DefenderWins,-80}
  };
  for (const auto& x : cases) {
    auto state=empty_position(MatchKind::SouthNorth);
    put(state,0,0,point(0,5,1),Flag);
    put(state,2,0,point(2,5,1),Flag);
    put(state,0,1,from,x.a);
    put(state,2,1,to,x.b);
    put(state,0,2,point(0,0,0),Platoon);
    put(state,2,2,point(2,0,0),Platoon);
    const Move move{static_cast<uint8_t>(from),static_cast<uint8_t>(to)};
    const auto view=observe(state,0,IdentityVisibility::AllIdentities);
    const OpeningMarks marks(view,false);
    const DecisionScorer base(view,rules,DecisionKind::FlagRoute), evidence(view,rules,DecisionKind::FlagRouteEvidence,&marks);
    expect_value(is_legal(state,move) && base.score(move).objective==x.score && evidence.score(move).objective==x.score &&
                 step(state,move,rules).outcome==x.outcome,"one-on-one material/exchange fixture failed");
  }
  std::cout << "PASS SouthNorth one-on-one exchanges=" << std::size(cases) << '\n';
}

inline void lost_win_regressions(const Rules& profile) {
  const auto rules=oracle_rules(profile,3);
  for (int seat : {0,3}) {
    const int enemy=(seat+1)%kSeats;
    auto root=two_flags(seat);
    put(root,seat,1,point(enemy,4,2),Corps);
    put(root,enemy,1,point(enemy,3,1),Bomb);
    const Move wrong{static_cast<uint8_t>(point(enemy,4,2)),static_cast<uint8_t>(point(enemy,4,1))};
    EndgameSolver solver(rules);
    const auto answer=solver.solve(root);
    const int perspective=team_of(seat)==0 ? 1 : -1;
    expect_value(answer.value==perspective && answer.distance==3 && answer.optimal.size()==1,
                 "C5 frozen root lost its unique three-ply solution");
    expect_value(is_legal(root,wrong),"C5 frozen wrong move must remain legal");
    step(root,wrong,rules);
    expect_value(solver.value(root)==-perspective,"C5 frozen wrong move did not lose");
  }
  std::cout << "PASS C5 frozen lost wins 1-0 (52->51) and 1-3 (22->21)\n";
}
}
