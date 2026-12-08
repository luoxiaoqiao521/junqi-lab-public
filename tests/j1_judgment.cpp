#include "../sim/archive_review.h"
#include "../sim/arena_development_turn.h"
#include "../sim/decision.h"
#include "../sim/tactical_search.h"
#include "b1_bomb_opportunity.h"
#include "bb_replay.h"
#include "k1_posterior_replay.h"
#include <fstream>

namespace {
using namespace jq;

enum class Mode { Scan, Label, Choose, Pick };

tactical::Analysis search(const State& board,const Rules& rules,int depth,uint64_t nodes) {
  tactical::Limits limits;
  limits.depth=depth;
  limits.nodes=nodes;
  return tactical::analyze(board,rules,limits);
}

int proof(const tactical::Analysis& value,int team) {
  if (!value.value) return 0;
  expect_value(value.terminal_distance.has_value() && value.depth>=*value.terminal_distance,
               "unverified tactical claim");
  return team==0 ? value.value : -value.value;
}

int action_key(Move move) {return move.from*kNodes+move.to;}

struct Job {
  Mode mode;
  const OpeningPrior& prior;
  const char* heartbeat;
  uint64_t seed;
  SimulationPolicy policy{};
  std::array<bb_replay::Model,6> models{};
  int completed=0;

  void tick() {
    std::ofstream progress(heartbeat,std::ios::trunc);
    progress<<"{\"completed\":"<<++completed<<"}\n";
  }
};

struct Replay {
  Job& job;
  int id, fold, recorded_result;
  Rules rules;
  std::vector<int> roots;
  PublicReplyHistory history;
  std::optional<DecisionHistory> decision;
  BehaviourHistory behaviour;
  bool live_pick;

  Replay(Job& j,int seq,int k,int result,const State& start,const Rules& config,std::vector<int> selected)
      : job(j),id(seq),fold(k),recorded_result(result),rules(config),roots(std::move(selected)),
        history(start,true),live_pick(j.mode==Mode::Pick && k==5) {
    if (job.mode==Mode::Choose) decision=decision_history(start,job.policy,rules);
    if (live_pick) decision=decision_history(start,simulation_policy("flag-route-belief"),rules);
  }

  void scan(const State& state,Move actual,const Observation& view) {
    const auto result=search(state,rules,4,50000);
    BombOpportunity bomb;
    bomb.record(view,history,job.prior,actual,false);
    std::cout<<' '<<proof(result,view.team(view.viewer))<<' '<<result.depth<<' '<<result.nodes
             <<' '<<result.budget_exhausted<<' '<<bomb.opportunities;
  }

  void label(const State& state,const Observation& view) {
    const int team=view.team(view.viewer);
    const auto root=search(state,rules,6,500000);
    const int claim=proof(root,team);
    std::vector<Move> legal;
    if (claim) legal_moves(state,legal);
    std::cout<<' '<<claim<<' '<<root.depth<<' '<<root.nodes<<' '<<root.budget_exhausted<<' '<<legal.size();
    for (const auto move:legal) {
      auto successor=state;
      step(successor,move,rules);
      const auto searched=search(successor,rules,5,200000);
      const int value=successor.result==Result::Draw ? 2 : proof(searched,team);
      std::cout<<' '<<action_key(move)<<' '<<value<<' '<<searched.nodes<<' '<<searched.budget_exhausted;
      job.tick();
    }
  }

  void pick(const State& state,const Observation& view) {
    const int index=k1_replay::checkpoint(state.ply);
    if (index<0) {
      std::cout<<" 0 0 0";
      return;
    }
    const auto marks=live_pick ? decision->marks() : history.public_support(view);
    const BehaviourEvidence evidence{behaviour,job.models[fold][index]};
    k1_replay::Scoring scorer;
    scorer.evaluate(state,view,marks,job.prior,index,&evidence);
    for (const int count:scorer.big[index]) std::cout<<' '<<count;
  }

  void inspect(const State& state,Move actual) {
    if (job.mode==Mode::Scan ? state.ply<20 || state.ply%5!=0 :
        !std::binary_search(roots.begin(),roots.end(),state.ply)) return;
    const auto view=observe(state,state.to_move);
    std::cout<<id<<' '<<state.ply<<' '<<recorded_result<<' '<<action_key(actual);
    switch (job.mode) {
      case Mode::Scan: scan(state,actual,view); break;
      case Mode::Label: label(state,view); break;
      case Mode::Choose: {
        Rng rng(mix_seed(job.seed,mix_seed(static_cast<uint64_t>(id),static_cast<uint64_t>(view.ply))));
        const auto scorer=game_scorer(view,rules,job.policy,decision ? &*decision : nullptr,&job.prior);
        Move move;
        expect_value(scorer.choose(rng,move),"policy did not select an action");
        std::cout<<' '<<action_key(move);
        break;
      }
      case Mode::Pick: pick(state,view); break;
    }
    std::cout<<'\n';
    job.tick();
  }

  void advance(const State& before,const State& after,const StepInfo& event) {
    if (decision) decision->advance(before,after,event,rules);
    if (job.mode==Mode::Scan || (job.mode==Mode::Pick && !live_pick)) history.advance(before,after,event,rules);
    if (job.mode==Mode::Pick) behaviour.advance(event.move,event.outcome,observe(after,kNone));
  }

  void control(const State& after) {
    if (job.mode==Mode::Scan || (job.mode==Mode::Pick && !live_pick)) history.after_control(after);
    if (decision) {
      decision->after_control(after);
      if (decision->terminal) decision->terminal->after_control(after);
    }
    if (job.mode==Mode::Pick) behaviour.retain(observe(after,kNone));
  }
};

void archive(Job& job,int id,int fold,std::vector<int> roots,Rules rules) {
  int first,ccw,reveal,result,plies;
  std::string hex;
  expect_value(bool(std::cin>>first>>ccw>>reveal>>result>>plies>>hex),"archive replay header");
  rules.ccw=ccw!=0;
  rules.marshal_reveals_flag=reveal==1;
  const ArchiveRows rows(decode_archive_tape(hex));
  expect_value(archive_first_seat(rows)==first,"archive opening seat");
  ArchiveReview review;
  review.render_frames=false;
  init_state(review.state,rows.layouts,first,rules);
  Replay replay(job,id,fold,result,review.state,rules,std::move(roots));
  int i=0;
  while (i<rows.entries && rows.byte(rows.row(i))==245) {
    review.control(rows,rows.row(i),i+1,rules);
    ++i;
    replay.control(review.state);
  }
  while (i<rows.entries) {
    const auto row=rows.row(i);
    expect_value(rows.byte(row)==95,"archive move missing");
    const auto before=review.state;
    const Move actual{static_cast<uint8_t>(rows.point(row+2)),static_cast<uint8_t>(rows.point(row+4))};
    replay.inspect(before,actual);
    review.play(rows,row,i+1,rules);
    ++i;
    const auto after_move=review.state;
    const auto event=review.last;
    while (i<rows.entries && rows.byte(rows.row(i))==245) {
      review.control(rows,rows.row(i),i+1,rules);
      ++i;
    }
    if (replay.decision && replay.decision->live) {
      replay.advance(before,review.state,review.last);
    } else {
      replay.advance(before,after_move,event);
      if (job.mode==Mode::Scan || job.mode==Mode::Pick || replay.decision) replay.control(review.state);
    }
  }
  expect_value(review.ended && review.captured_flag==kNone && int(review.state.result)==result &&
               review.state.ply==plies,"archive ending differs");
}

void iteration(Job& job,int id,int fold,std::vector<int> roots,const Rules& rules) {
  uint64_t seed,opening;
  int first,result,plies;
  expect_value(bool(std::cin>>seed>>opening>>first>>result>>plies),"iteration replay header");
  Rng rng(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  uint64_t fingerprint=0;
  for (auto& row:layouts) generate_layout(row,rng);
  for (const auto& row:layouts) for (const int rank:row) fingerprint=mix_seed(fingerprint,rank+1);
  const int expected=rules.random_first_seat ? int(rng.below(kSeats)) : 0;
  expect_value(first==expected && opening==fingerprint && plies>0 && plies<=400,"iteration opening differs");
  State state;
  init_state(state,layouts,first,rules);
  Replay replay(job,id,fold,result,state,rules,std::move(roots));
  for (int i=0;i<plies;++i) {
    std::array<int,8> stored{};
    for (auto& value:stored) expect_value(bool(std::cin>>value),"iteration event missing");
    expect_value(stored[2]>=0 && stored[2]<kNodes && stored[3]>=0 && stored[3]<kNodes,"iteration move shape");
    const Move action{static_cast<uint8_t>(stored[2]),static_cast<uint8_t>(stored[3])};
    expect_value(state.result==Result::Ongoing && is_legal(state,action),"iteration action rejected");
    const auto before=state;
    replay.inspect(before,action);
    const auto event=step(state,action,rules);
    const auto out=arena_public_event(state.ply,event);
    expect_value(stored==std::array<int,8>{out.ply,out.actor,out.from,out.to,out.collision,out.reveal,
                                         out.retired,out.skipped},"iteration event differs");
    replay.advance(before,state,event);
  }
  const auto ending=state.result==Result::Ongoing && state.ply==400 ? Result::Truncated : state.result;
  expect_value(int(ending)==result && state.ply==plies,"iteration ending differs");
}

int run(Job& job,const Rules& human,const Rules& dark,const Rules& reveal) {
  if (job.mode==Mode::Pick) for (auto& model:job.models) model=bb_replay::read_model();
  int id,fold,count;
  char tag;
  while (std::cin>>tag>>id>>fold>>count) {
    expect_value(count>=0 && count<=400 && fold>=0 && fold<=5,"invalid replay request");
    std::vector<int> roots(static_cast<size_t>(count));
    for (auto& ply:roots) expect_value(bool(std::cin>>ply),"selected root missing");
    expect_value(std::is_sorted(roots.begin(),roots.end()),"selected roots out of order");
    if (tag=='G') archive(job,id,fold,std::move(roots),human);
    else if (tag=='D' || tag=='R') iteration(job,id,fold,std::move(roots),tag=='D'?dark:reveal);
    else return 2;
    std::cout<<"D "<<id<<'\n';
    job.tick();
  }
  return std::cin.eof() ? 0 : 3;
}
}

int main(int argc,char** argv) {
  if (argc!=9) return 2;
  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);
  try {
    Rules human,dark,reveal;
    std::string error;
    if (!parse_rules(archive_review_rules(read_text(argv[1]),false),human,error) ||
        !parse_rules(read_text(argv[2]),dark,error) || !parse_rules(read_text(argv[3]),reveal,error)) return 3;
    const auto prior=load_opening_prior(argv[4]);
    const std::string verb=argv[5];
    if (!prior || (verb!="scan" && verb!="label" && verb!="choose" && verb!="pick")) return 2;
    const auto mode=verb=="scan"?Mode::Scan:verb=="label"?Mode::Label:verb=="choose"?Mode::Choose:Mode::Pick;
    Job job{mode,prior->weights,argv[6],std::stoull(argv[7])};
    if (mode==Mode::Choose) job.policy=simulation_policy(argv[8]);
    return run(job,human,dark,reveal);
  } catch (const std::exception&) {
    std::cerr<<"J1 native replay rejected\n";
    return 4;
  }
}
