#include "../sim/replay.h"
#include "p0_3_ledger.h"
#include "full_information_fixtures.h"

namespace {
using namespace p0;
using jq::expect_value;
using c5::point;

Move between(int from,int to) { return {static_cast<uint8_t>(from),static_cast<uint8_t>(to)}; }

void observe_root(Ledger& ledger,const Scan& scan,const State& state,const Rules& rules) {
  ledger.root(scan,observe(state,kNone),state.out,rules);
}

StepInfo fixture_move(Ledger& ledger,State& state,Move move,const Rules& rules,const OpeningMarks* evidence=nullptr) {
  const auto view=observe(state,state.to_move);
  const auto scan=classify(view,evidence ? *evidence : OpeningMarks(view,false),state.out,rules);
  observe_root(ledger,scan,state,rules);
  State prior;
  StepInfo event;
  expect_value(apply_checked(state,move,rules,prior,event),"illegal diagnostic fixture move");
  ledger.record(scan,prior.out,event,state);
  return event;
}

State three_seats() {
  auto state=c5::two_flags();
  c5::put(state,2,0,point(2,5,1),Flag);
  c5::put(state,0,1,point(0,4,2),Platoon);
  c5::put(state,2,1,point(2,4,2),Platoon);
  c5::put(state,1,1,point(1,4,2),Company);
  return state;
}

void counter_loss(const Rules& rules) {
  auto state=three_seats();
  c5::put(state,1,2,point(0,4,1),Regiment);
  c5::put(state,1,3,point(2,4,1),Regiment);
  Ledger ledger;
  fixture_move(ledger,state,between(point(0,4,2),point(0,5,2)),rules);
  fixture_move(ledger,state,between(point(0,4,1),point(0,5,1)),rules);
  fixture_move(ledger,state,between(point(2,4,2),point(2,5,2)),rules);
  fixture_move(ledger,state,between(point(2,4,1),point(2,5,1)),rules);
  const auto& w=ledger.rows[W3];
  expect_value(w.first==0 && w.team==0 && w.degraded && state.result==Result::Team1Wins &&
               settle(w.team,state.result)==Settlement::CounterLoss,"first W3 team did not remain locked through defeat");
  std::cout << "PASS P0-3 counter_loss_after_window\n";
}

Ledger quiet_finish(Rules rules,bool truncate) {
  auto state=three_seats();
  if (truncate) rules.truncation_cap=2;
  Ledger ledger;
  while (state.result==Result::Ongoing) {
    const int seat=state.to_move;
    const int a=point(seat,4,2), b=point(seat,5,2);
    fixture_move(ledger,state,between(state.seat_at[a]==seat ? a : b,state.seat_at[a]==seat ? b : a),rules);
  }
  expect_value(ledger.rows[W3].first==0 && ledger.rows[W3].team==0,"quiet finish lost first W3");
  return ledger;
}

void quiet_controls(const Rules& rules) {
  const auto draw=quiet_finish(rules,false);
  Score score;
  score.add(settle(draw.rows[W3].team,draw.result));
  expect_value(draw.reason==EndReason::NoProgressDraw && draw.plies==rules.no_progress_limit &&
               score.bounds()==std::pair<double,double>{0.5,0.5},"quiet limit did not produce a natural half point");
  std::cout << "PASS P0-3 draw_after_window\n";
  const auto cap=quiet_finish(rules,true);
  score.add(settle(cap.rows[W3].team,cap.result));
  score.add(Settlement::NoHit);
  expect_value(cap.reason==EndReason::PlyCap && score.n==2 && score.unknown==1 &&
               score.bounds()==std::pair<double,double>{0.25,0.75},"cap did not contribute its unknown score bounds");
  std::cout << "PASS P0-3 truncated_after_window\n";
}

void last_mover(const Rules& rules) {
  auto state=c5::two_flags();
  const auto attack=between(point(1,4,1),point(1,4,2));
  c5::put(state,0,1,attack.from,Platoon);
  c5::put(state,1,1,attack.to,Platoon);
  OpeningMarks evidence(observe(state,0),false);
  evidence.ranks[attack.to]=1u<<Platoon;
  Ledger ledger;
  const auto result=fixture_move(ledger,state,attack,rules,&evidence);
  expect_value(result.end_reason==EndReason::SimultaneousExhaustion && !ledger.rows[W1].roots,
               "simultaneous last-mover removal falsely certified W1");

  auto hq=c5::two_flags();
  const auto enter=between(point(1,4,3),point(1,5,3));
  c5::put(hq,0,1,enter.from,Regiment);
  c5::put(hq,1,1,enter.to,Platoon);
  evidence=OpeningMarks(observe(hq,0),false);
  evidence.ranks[enter.to]=1u<<Platoon;
  Ledger hq_ledger;
  const auto enter_result=fixture_move(hq_ledger,hq,enter,rules,&evidence);
  expect_value(enter_result.end_reason==EndReason::SimultaneousExhaustion && !hq_ledger.rows[W1].roots,
               "entry into false HQ falsely certified W1");

  auto flag=c5::two_flags();
  const auto capture=between(point(1,4,1),point(1,5,1));
  c5::put(flag,0,1,capture.from,Bomb);
  c5::put(flag,1,1,point(1,4,0),Company);
  evidence=OpeningMarks(observe(flag,0),false);
  evidence.ranks[capture.to]=1u<<Flag;
  Ledger known;
  const auto flag_result=fixture_move(known,flag,capture,rules,&evidence);
  expect_value(flag_result.outcome==Outcome::BothRemoved && flag.result==Result::Team0Wins &&
               known.rows[W1].roots==1 && known.played_win==1,"pinned final flag failed win-before-retirement boundary");
}

void surprise(const Rules& rules,int actor) {
  auto state=c5::two_flags(actor);
  const int enemy=(actor+1)%kSeats;
  const auto capture=between(point(enemy,4,1),point(enemy,5,1));
  c5::put(state,actor,1,capture.from,Regiment);
  c5::put(state,enemy,1,point(enemy,4,0),Company);
  c5::put(state,enemy,2,point(enemy,5,3),Platoon);
  Ledger ledger;
  fixture_move(ledger,state,capture,rules);
  expect_value(settle(team_of(actor),state.result)==Settlement::Win &&
               settle(1-team_of(actor),state.result)==Settlement::CounterLoss &&
               !ledger.rows[W1].roots && !ledger.rows[W2].roots && !ledger.rows[W3].roots &&
               settle(ledger.rows[W1].team,state.result)==Settlement::NoHit,"surprise win backfilled a certified window");
}

void oracle_control(const Rules& rules,int actor) {
  auto state=c5::two_flags(actor);
  const int enemy=(actor+1)%kSeats;
  c5::put(state,actor,1,point(enemy,4,1),Bomb);
  c5::put(state,enemy,1,point(enemy,4,0),Company);
  const auto view=observe(state,actor);
  OpeningMarks known(view,false);
  known.ranks[point(enemy,5,1)]=1u<<Flag;
  known.ranks[point(enemy,4,0)]=1u<<Company;
  const auto scan=classify(view,known,state.out,c5::oracle_rules(rules,1));
  expect_value(scan.small_singletons && scan.oracle_win,"oracle win should be relative to the acting team");
}

State projected_position(const Rules& rules,bool mate,bool mate_moves,bool danger) {
  auto state=c5::empty_position();
  const int victim=next_seat(0,rules), rival=(victim+2)%kSeats;
  // The next nominal seat is the victim. Removing it lets seat 2 go before the remaining rival.
  c5::put(state,0,0,point(0,5,1),Flag);
  c5::put(state,victim,0,point(victim,5,1),Flag);
  c5::put(state,0,1,point(victim,4,1),Bomb);
  c5::put(state,rival,0,point(rival,5,1),Flag);
  c5::put(state,rival,1,danger ? point(2,4,1) : point(rival,4,2),Regiment);
  if (mate) {
    c5::put(state,2,0,point(2,5,1),Flag);
    if (mate_moves) c5::put(state,2,1,point(2,4,2),Engineer);
    else {
      c5::put(state,2,1,point(2,5,2),Platoon);
      c5::put(state,2,2,point(2,4,2),Mine);
      c5::put(state,2,3,point(2,5,3),Company);
    }
  } else if (danger) {
    c5::put(state,rival,2,point(0,4,1),Regiment);
  }
  return state;
}

void projection_controls(const Rules& rules) {
  const int victim=next_seat(0,rules);
  const auto move=between(point(victim,4,1),point(victim,5,1));
  for (const auto& test:{std::array<bool,3>{true,true,true},{true,false,true},{true,false,false},{false,false,true}}) {
    const auto [mate,mate_moves,danger]=test;
    auto state=projected_position(rules,mate,mate_moves,danger);
    const auto view=observe(state,0);
    OpeningMarks known(view,false);
    known.ranks[move.to]=1u<<Flag;
    const int rival=(victim+2)%kSeats;
    known.ranks[danger ? point(2,4,1) : point(rival,4,2)]=1u<<Regiment;
    if (mate_moves) known.ranks[point(2,4,2)]=1u<<Engineer;
    const auto proven=review_taxonomy::singleton_view(view,review_taxonomy::rank_masks(view,&known));
    const auto expected=mate_moves ? FlagReply::Clear : danger ? FlagReply::Risk : FlagReply::Clear;
    expect_value(projected_elimination(proven,known,state.out,move,Outcome::BothRemoved,rules)==expected,
                 "projected W2a first actor differs from fixture");
    expect_value(classify(view,known,state.out,rules).hit[W2a]==(expected==FlagReply::Clear),
                 "W2a classifier differs from projected elimination");
    if (mate) {
      auto short_cap=rules;
      short_cap.truncation_cap=1;
      expect_value(projected_elimination(proven,known,state.out,move,Outcome::BothRemoved,short_cap)==FlagReply::Unresolved,
                   "W2a certified a truncated continuation");
    }
    expect_value(is_legal(state,move),"fixture flag attack must be a legal move");
    const auto info=step(state,move,rules);
    expect_value(info.exit_reason[victim]==ExitReason::FlagRemoved &&
                 info.exit_reason[0]==ExitReason::MovablePiecesExhausted,"native W2a retirement differs");
    if (mate) {
      expect_value(state.to_move==(mate_moves ? 2 : rival),"native first actual actor differs");
      expect_value(mate_moves || (info.skipped_mask&(1u<<2)),"fixture did not skip the blocked living ally");
    }
    else expect_value(state.result==Result::Team1Wins,"native exhausted last actor did not lose");
  }
}

void truth_positive(int actor,const Rules& rules) {
  auto a=c5::two_flags(actor);
  const int enemy=(actor+1)%kSeats;
  const auto move=between(point(enemy,4,1),point(enemy,5,1));
  const int decoy=point(enemy,5,3);
  c5::put(a,actor,1,move.from,Bomb);
  c5::put(a,enemy,1,decoy,Platoon);
  c5::put(a,enemy,2,point(enemy,4,0),Company);
  auto b=a;
  std::swap(b.rank_at[move.to],b.rank_at[decoy]);
  std::swap(b.rank_of[b.id_at[move.to]],b.rank_of[b.id_at[decoy]]);
  const auto public_a=observe(a,actor),public_b=observe(b,actor);
  OpeningMarks known(public_a,false);
  known.ranks[move.to]=known.ranks[decoy]=(1u<<Flag)|(1u<<Platoon);
  const auto x=classify(public_a,known,a.out,rules),y=classify(public_b,known,b.out,rules);
  expect_value(same_observation(public_a,public_b) && x.hit==y.hit && !x.hit[W1] &&
               is_legal(a,move) && is_legal(b,move),"hidden flag exchange changed public certification");
  known.ranks[move.to]=1u<<a.rank_at[move.to];
  const auto leaking_a=classify(public_a,known,a.out,rules);
  known.ranks[move.to]=1u<<b.rank_at[move.to];
  const auto leaking_b=classify(public_b,known,b.out,rules);
  expect_value(leaking_a.hit[W1] && !leaking_b.hit[W1],"truth-reading W1 positive control failed");
}

void hidden_controls(const Rules& rules) {
  for (int test=0;test<16;++test) {
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    Rng rng(12065800+static_cast<uint64_t>(test));
    for (auto& row:layouts) generate_layout(row,rng);
    const int actor=test%kSeats, enemy=(actor+1+2*(test/4%2))%kSeats;
    State a,b;
    init_state(a,layouts,actor,rules);
    auto& ranks=layouts[enemy];
    const auto low=std::find(std::begin(ranks),std::end(ranks),Platoon);
    const auto high=std::find(std::begin(ranks),std::end(ranks),Marshal);
    std::iter_swap(low,high);
    expect_value(valid_layout(ranks),"invalid hidden rank exchange");
    init_state(b,layouts,actor,rules);
    PublicReplyHistory ha(a,true,true),hb(b,true,true);
    int checked=0;
    for (int ply=0;ply<9;++ply) {
      expect_value(same_observation(observe(a,kNone),observe(b,kNone)),"hidden swap changed prefix");
      if (a.to_move==actor) {
        const auto va=observe(a,actor),vb=observe(b,actor);
        const auto ka=review_taxonomy::public_support(a,ha),kb=review_taxonomy::public_support(b,hb);
        const auto x=classify(va,ka,a.out,rules),y=classify(vb,kb,b.out,rules);
        expect_value(same_observation(va,vb) && ka.ranks==kb.ranks &&
                     x.hit==y.hit && x.winning_actions==y.winning_actions,"hidden swap changed public windows");
        ++checked;
      }
      std::vector<Move> legal;
      legal_moves(a,legal);
      const auto quiet=std::find_if(legal.begin(),legal.end(),[&](Move m){return a.seat_at[m.to]<0 && is_legal(b,m);});
      expect_value(quiet!=legal.end(),"no common quiet prefix move");
      const auto pa=a,pb=b;
      const auto ea=step(a,*quiet,rules),eb=step(b,*quiet,rules);
      ha.advance(pa,a,ea,rules);
      hb.advance(pb,b,eb,rules);
    }
    expect_value(checked>=3,"hidden swap prefix did not revisit the actor");
    truth_positive(actor,rules);
  }
  std::cout << "PASS P0-3 hidden swaps 16/16; truth-reading controls 16/16\n";
}

void fixtures(const std::string& profile) {
  Rules rules;
  std::string error;
  expect_value(parse_rules(read_text(profile),rules,error),error.c_str());
  counter_loss(rules);
  quiet_controls(rules);
  last_mover(rules);
  surprise(rules,0);
  surprise(rules,1);
  oracle_control(rules,0);
  oracle_control(rules,1);
  projection_controls(rules);
  std::cout << "PASS P0-3 last_mover_vs_pinned_flag, W2a projections, no-window win/loss, public oracle teams\n";
  hidden_controls(rules);
}

void diagnose(const std::string& path) {
  const auto raw=read_text(path);
  const auto header=parse_json(raw.substr(0,raw.find('\n')));
  Rules rules;
  const auto opening=replay_initial(header,rules);
  expect_value(opening.match==MatchKind::FourSeats && rules.eliminate_exhausted_movers,
               "expected frozen four-dark exhaustion profile");
  PublicReplyHistory history(opening,true,true);
  Ledger ledger;
  replay(path,false,[&](const State& before,const StepInfo& info,const State& after) {
    const auto view=observe(before,before.to_move);
    const auto known=review_taxonomy::public_support(before,history);
    const auto scan=classify(view,known,before.out,rules);
    observe_root(ledger,scan,before,rules);
    ledger.record(scan,before.out,info,after);
    history.advance_settlement(before,after,info,rules);
  });
  ledger.write(std::cout);
}
}

int main(int argc,char** argv) {
  try {
    if (argc==3 && std::string(argv[1])=="--fixtures") fixtures(argv[2]);
    else {
      expect_value(argc>=2,"provide trajectories or --fixtures RULESET");
      for (int i=1;i<argc;++i) diagnose(argv[i]);
    }
    return 0;
  } catch (const std::exception& error) {
    std::cerr << "P0-3 FAIL " << error.what() << '\n';
    return 1;
  }
}
