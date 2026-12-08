#pragma warning(push)
#pragma warning(disable:4715)
#define main legacy_arena_input_main
#include "deadline_opening.cpp"
#undef main
#pragma warning(pop)

#include "../sim/arena_protocol.h"
#include <numeric>

namespace {
struct WireStep {
  Move move;
  int actor, removed, skipped;
  Outcome outcome;
};

WireStep wire_step(const StepInfo& step, int ply) {
  std::ostringstream text;
  arena_event_json(text,arena_public_event(ply,step));
  const auto doc=parse_json(text.str());
  const auto& a=doc.array;
  single_case_check(a[0].integer()==ply && a[5].integer()==0,"unexpected wire profile");
  return { {uint8_t(a[2].integer()),uint8_t(a[3].integer())},a[1].integer(),
           a[6].integer(),a[7].integer(),Outcome(a[4].integer()) };
}

using OwnOpening=std::array<int8_t,kNodes>;

State public_opening(const OwnOpening& own,int viewer,int first) {
  State state{};
  state.to_move=int8_t(first);
  std::fill_n(state.seat_at,kNodes,int8_t(kNone));
  std::fill_n(state.rank_at,kNodes,int8_t(Unknown));
  for (int s=0;s<kSeats;++s) for (int slot=0;slot<kPiecesPerSeat;++slot) {
    const int n=layout_slot_node(s,slot);
    state.seat_at[n]=int8_t(s);
    state.rank_at[n]=s==viewer ? own[n] : int8_t(Unknown);
  }
  return state;
}

StepInfo restore_step(State& p,const WireStep& step,const Rules& rules) {
  const Move m=step.move;
  const int defender=p.seat_at[m.to];
  single_case_check(step.actor==p.to_move && step.actor==p.seat_at[m.from],"wrong projected actor");
  const auto rank=p.rank_at[m.from];
  if (step.outcome==Outcome::Move || step.outcome==Outcome::AttackerWins) {
    p.seat_at[m.to]=p.seat_at[m.from];
    p.rank_at[m.to]=rank;
  } else if (step.outcome==Outcome::BothRemoved) {
    p.seat_at[m.to]=p.rank_at[m.to]=-1;
  }
  p.seat_at[m.from]=p.rank_at[m.from]=-1;
  StepInfo e{m,int8_t(step.actor),step.outcome,uint8_t(step.removed),0};
  e.skipped_mask=uint8_t(step.skipped);
  if (defender>=0 && (step.removed&(1<<defender)) && Board::get().node(m.to).kind==NodeKind::HQ &&
      step.outcome!=Outcome::DefenderWins)
    e.exit_reason[defender]=ExitReason::FlagRemoved;
  const bool removed_defender=step.outcome==Outcome::AttackerWins || step.outcome==Outcome::BothRemoved;
  p.no_progress=step.outcome!=Outcome::Move && (!rules.reset_on_capture_only || removed_defender)
    ? 0 : p.no_progress+1;
  for (int s=0;s<kSeats;++s) p.out[s]=p.out[s] || (step.removed&(1<<s));
  for (int n=0;n<kNodes;++n) if (p.seat_at[n]>=0 && p.out[p.seat_at[n]]) p.seat_at[n]=p.rank_at[n]=-1;
  int next=step.actor;
  do { next=next_seat(next,rules); } while(next!=step.actor && (p.out[next] || (step.skipped&(1<<next))));
  p.to_move=int8_t(next);
  ++p.ply;
  return e;
}

OwnOpening recover_opening(const Observation& last,const std::vector<WireStep>& events,int& lost) {
  std::array<int,kNodes> origins{};
  std::iota(origins.begin(),origins.end(),0);
  for (const auto& e:events) {
    const auto m=e.move;
    if (e.outcome==Outcome::Move || e.outcome==Outcome::AttackerWins) origins[m.to]=origins[m.from];
    origins[m.from]=kNone;
  }
  OwnOpening own;
  own.fill(Unknown);
  std::array<int,RankCount> remaining{};
  std::copy_n(kRankCount,RankCount,remaining.begin());
  for (int n=0;n<kNodes;++n) if(last.seat_at(n)==last.viewer) {
    single_case_check(origins[n]>=0 && last.rank_at(n)>=0,"own token provenance was lost");
    own[origins[n]]=int8_t(last.rank_at(n));
    --remaining[last.rank_at(n)];
  }
  lost=std::accumulate(remaining.begin(),remaining.end(),0);
  const auto kinds=std::count_if(remaining.begin(),remaining.end(),[](int n){return n>0;});
  if (kinds==1) {
    const auto rank=int(std::find_if(remaining.begin(),remaining.end(),[](int n){return n>0;})-remaining.begin());
    for (int slot=0;slot<kPiecesPerSeat;++slot) {
      auto& n=own[layout_slot_node(last.viewer,slot)];
      if(n==Unknown) n=int8_t(rank);
    }
  }
  return own;
}

bool same_marks(const OpeningMarks& a,const OpeningMarks& b) {
  if (a.ranks!=b.ranks || a.moved!=b.moved) return false;
  for(int s=0;s<kSeats;++s)
    if(a.removed[s].size!=b.removed[s].size || a.removed[s].exhausted!=b.removed[s].exhausted ||
       a.removed[s].confirmed!=b.removed[s].confirmed || a.removed[s].masks!=b.removed[s].masks) return false;
  return true;
}

struct Choice {
  Move fallback, selected;
  std::vector<Move> slate;
  std::vector<std::vector<double>> features;
  std::vector<double> scores;
};

Choice pick(const SeatDecision& d,const OpeningMarks& raw,const PublicReplyHistory& history,
            const StudentNetwork& model,const Rules& rules) {
  Move base;
  Rng rng(134779+uint64_t(d.observation.viewer));
  single_case_check(DecisionScorer(d.observation,rules,DecisionKind::CollisionHeuristic).choose(rng,base),
                    "no public fallback");
  base=plan(d,raw,base,history.last_moves()[d.observation.viewer],rules);
  const auto marks=history.for_actor(d.observation,raw);
  Choice choice{base,{},budget_candidates(d,base,rules,4),{},{}};
  for(const auto m:choice.slate) {
    choice.features.push_back(student_features(d,marks,m,&rules));
    choice.scores.push_back(model.score(choice.features.back(),false));
  }
  choice.selected=student_pick(d,marks,base,choice.slate,model,rules,false);
  return choice;
}

void compare(const EarlyPrefix& native,const OwnOpening& trusted,const std::vector<WireStep>& events,
             int first,const StudentNetwork& model,const Rules& rules,int tag) {
  const auto decision=seat_decision(native.state);
  const auto packet=parse_json(arena_development_turn(decision,{},881));
  SeatDecision d{arena_observation(packet),{}};
  for (const auto& move:packet.at("legal").array) d.actions.push_back(arena_move(move));
  single_case_check(same_observation(d.observation,decision.observation) && d.actions==decision.actions,
                    "wire decision not equal to native decision");
  const int actor=d.observation.viewer;
  const auto native_choice=pick(decision,native.marks[actor],native.reply_history,model,rules);
  int lost;
  const auto recovered=recover_opening(d.observation,events,lost);
  for(int enhanced:{0,1}) {
    auto p=public_opening(enhanced?trusted:recovered,actor,first);
    PublicReplyHistory history(p,true);
    OpeningMarks marks(observe(p,actor),true);
    int hq=0, skipped=0;
    for(const auto& row:events) {
      const auto before=p;
      const auto e=restore_step(p,row,rules);
      const auto fact=settled_flag_capture(observe(before,kNone),e,rules);
      hq+=fact.has_value();
      skipped+=e.skipped_mask!=0;
      history.advance(before,p,e,rules,fact);
      advance_contact_ranks(marks,observe(before,actor),observe(p,actor),e.move,e.outcome,rules,fact);
    }
    single_case_check(same_observation(observe(p,actor),d.observation),"projected wire prefix disagrees with turn");
    const auto w=pick(d,marks,history,model,rules);
    const auto nm=native.reply_history.for_actor(decision.observation,native.marks[actor]);
    const auto wm=history.for_actor(d.observation,marks);
    std::cout<<"ROOT "<<tag<<' '<<d.observation.ply<<' '<<actor<<' '<<lost<<' '<<hq<<' '<<skipped<<' '<<enhanced<<' '
      <<same_marks(nm,wm)<<' '<<(native_choice.fallback==w.fallback)<<' '<<(native_choice.slate==w.slate)<<' '
      <<(native_choice.features==w.features)<<' '<<(native_choice.scores==w.scores)<<' '
      <<early_action_key(native_choice.selected)<<' '<<early_action_key(w.selected)<<'\n';
  }
}

std::string opening_wire(const State& start,int actor) {
  std::ostringstream out;
  arena_own_opening(out,start,actor);
  return out.str();
}

OwnOpening only_own(const State& start,int actor) {
  OwnOpening own;
  own.fill(Unknown);
  const auto wire=parse_json(opening_wire(start,actor));
  single_case_check(wire.array.size()==kPiecesPerSeat,"wrong opening stock size");
  for(int slot=0;slot<kPiecesPerSeat;++slot) {
    const auto& pair=wire.array[slot].array;
    const int n=layout_slot_node(actor,slot);
    single_case_check(pair.size()==2 && pair[0].integer()==n && start.seat_at[n]==actor &&
                      pair[1].integer()==start.rank_at[n],"opening projection left the recipient's seats");
    own[n]=int8_t(pair[1].integer());
  }
  return own;
}

void natural_roots(uint64_t seed,const Rules& rules,const StudentNetwork& model) {
  const auto start=opening(seed,rules);
  EarlyPrefix game(start,seed);
  std::vector<WireStep> events;
  std::array<bool,kSeats> first_seen{};
  bool hq_seen=false, skip_seen=false;
  auto streams=review_streams(mix_seed(20741,seed));
  Rng frozen_fixture_random(mix_seed(seed,1));
  while(game.state.result==Result::Ongoing && game.state.ply<720) {
    const auto d=seat_decision(game.state);
    const int actor=d.observation.viewer;
    const auto* last=events.empty()?nullptr:&events.back();
    const bool hq=last && Board::get().node(last->move.to).kind==NodeKind::HQ && last->outcome!=Outcome::Move;
    const bool skip=last && last->skipped;
    if(!first_seen[actor] || (hq && !hq_seen) || (skip && !skip_seen)) {
      compare(game,only_own(start,actor),events,start.to_move,model,rules,int(seed));
      first_seen[actor]=true;
      hq_seen|=hq;
      skip_seen|=skip;
    }
    Move m;
    if(seed==998123) single_case_check(DecisionScorer(d.observation,rules,DecisionKind::Random).choose(frozen_fixture_random,m),
                                      "skip fixture lost its legal action");
    else if(seed==8161 && (actor==0 || actor==2)) m=d.actions.front();
    else m=ordinary_dark_move(game,d,rules,OrdinaryDarkPolicy::Tactical,streams[actor]);
    if(seed==8161 && game.state.ply==0 && actor==3) m={94,0};
    StepInfo e;
    single_case_check(is_legal(game.state,m),"audit driver chose an illegal action");
    game.play(m,0,rules,&e);
    events.push_back(wire_step(e,game.state.ply));
  }
}

void place_rank(int8_t (&layout)[kPiecesPerSeat],int slot,int rank) {
  const auto p=std::find(std::begin(layout),std::end(layout),rank);
  single_case_check(p!=std::end(layout),"missing inventory");
  std::swap(layout[slot],*p);
  single_case_check(valid_layout(layout),"invalid audit deployment");
}

void double_loss(const Rules& rules,const StudentNetwork* model) {
  Rng layout(3);
  int8_t layouts[kSeats][kPiecesPerSeat];
  for(auto& l:layouts) generate_layout(l,layout);
  place_rank(layouts[0],0,Platoon);
  place_rank(layouts[0],4,Company);
  place_rank(layouts[1],0,Regiment);
  place_rank(layouts[3],4,Regiment);
  std::string prior;
  for(int tag:{1,2}) {
    State start;
    init_state(start,layouts,1,rules);
    const auto scoped=opening_wire(start,0);
    const int enemy_rank=layouts[1][0]==Platoon ? Company : Platoon;
    int8_t other[kSeats][kPiecesPerSeat];
    for(int s=0;s<kSeats;++s) std::copy_n(layouts[s],kPiecesPerSeat,other[s]);
    place_rank(other[1],0,enemy_rank);
    State changed;
    init_state(changed,other,1,rules);
    single_case_check(scoped==opening_wire(changed,0) &&
                      opening_wire(start,1)!=opening_wire(changed,1),"opening leaked another seat");
    EarlyPrefix game(start,3);
    std::vector<WireStep> events;
    for(auto m:{Move{30,4},Move{61,66},Move{94,0}}) {
      single_case_check(is_legal(game.state,m),"double loss fixture rejected a move");
      StepInfo e;
      game.play(m,0,rules,&e);
      events.push_back(wire_step(e,game.state.ply));
    }
    const auto packet=arena_development_turn(seat_decision(game.state),{},77);
    if(tag==1) prior=packet;
    else single_case_check(packet==prior,"double loss fixture changed the first decision packet");
    const auto restored=only_own(start,0);
    single_case_check(restored[0]==(tag==1?Platoon:Company) && restored[4]==(tag==1?Company:Platoon),
                      "opening packet could not recover own losses by entity");
    if(model) compare(game,restored,events,1,*model,rules,tag);
    std::swap(layouts[0][0],layouts[0][4]);
  }
}
}

int main(int argc,char** argv) {
  try {
    single_case_check(argc==2 || (argc==3 && std::string(argv[2])=="--wire-opening"),"expected frozen rule path");
    Rules rules;
    std::string error;
    single_case_check(parse_rules(read_text(argv[1]),rules,error) && rules.eliminate_exhausted_movers &&
                      !rules.marshal_reveals_flag && !rules.draw_before_win,"unexpected parity rules");
    if(argc==3) {
      double_loss(rules,nullptr);
      std::cout<<"PASS double-loss and other-seat opening wire invariance\n";
      return 0;
    }
    StudentNetwork model;
    single_case_check(model.load(std::cin,true),"invalid frozen 44-dimensional student");
    double_loss(rules,&model);
    for(uint64_t seed:{8161,8167,8171,8179,34129500,34129501,998123}) natural_roots(seed,rules,model);
    return 0;
  } catch(const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
