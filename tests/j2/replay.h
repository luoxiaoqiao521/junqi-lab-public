#pragma once
#include "../../sim/archive_review.h"
#include "../../sim/arena_development_turn.h"
#include "../../sim/decision.h"
#include <chrono>
#include <fstream>

namespace j2 {

using namespace jq;

inline bool equivalent(const tactical::Analysis& a,const tactical::Analysis& b) {
  return a.value==b.value && a.depth==b.depth && a.move==b.move && a.terminal_distance==b.terminal_distance &&
         a.nodes==b.nodes && a.table_hits==b.table_hits && a.proof_nodes==b.proof_nodes &&
         a.replies_checked==b.replies_checked && a.table_peak_bytes==b.table_peak_bytes &&
         a.budget_exhausted==b.budget_exhausted;
}

struct ReplayJob {
  const OpeningPrior& prior;
  const char* heartbeat;
  uint64_t seed;
  bool parity;
  SimulationPolicy policy{};
  int completed=0;

  void tick() {
    std::ofstream progress(heartbeat,std::ios::trunc);
    progress<<"{\"completed\":"<<++completed<<"}\n";
  }
};

struct Replay {
  ReplayJob& job;
  int id, fold, result;
  const Rules& rules;
  const std::vector<int>& roots;
  std::optional<DecisionHistory> history;

  Replay(ReplayJob& j,int index,int k,int final_result,const Rules& config,const std::vector<int>& plies,
         const State& opening)
      : job(j),id(index),fold(k),result(final_result),rules(config),roots(plies),
        history(j.parity ? std::nullopt : decision_history(opening,j.policy,rules)) {}

  void inspect(const State& state,Move actual) {
    if (!std::binary_search(roots.begin(),roots.end(),state.ply)) return;
    const auto view=observe(state,state.to_move);
    std::cout<<id<<' '<<state.ply<<' '<<result<<' '<<actual.from*kNodes+actual.to;
    if (job.parity) {
      const auto full=observe(state,state.to_move,IdentityVisibility::AllIdentities);
      const auto rebuilt=visible_terminal_board(full);
      tactical::Limits limits;
      limits.depth=6;
      limits.nodes=500000;
      const auto truth=tactical::analyze(state,rules,limits);
      const bool same=rebuilt && equivalent(truth,tactical::analyze(*rebuilt,rules,limits));
      const int sign=view.team(view.viewer)==0 ? 1 : -1;
      std::cout<<' '<<same<<' '<<sign*truth.value<<' '<<truth.depth<<' '<<truth.nodes<<' '<<truth.budget_exhausted;
    } else {
      const auto start=std::chrono::steady_clock::now();
      Rng rng(mix_seed(job.seed,mix_seed(static_cast<uint64_t>(id),static_cast<uint64_t>(view.ply))));
      auto scorer=game_scorer(view,rules,job.policy,&*history,&job.prior);
      scorer.search.fold=static_cast<size_t>(fold);
      Move chosen;
      expect_value(scorer.choose(rng,chosen) && is_legal(state,chosen),"J2 invalid selected action");
      const auto elapsed=std::chrono::steady_clock::now()-start;
      std::cout<<' '<<chosen.from*kNodes+chosen.to<<' '
               <<std::chrono::duration_cast<std::chrono::microseconds>(elapsed).count();
    }
    std::cout<<'\n';
    job.tick();
  }
};

void archive_replay(ReplayJob& job,int id,int fold,const std::vector<int>& roots,Rules rules) {
  int first,ccw,reveal,result,plies;
  std::string hex;
  expect_value(bool(std::cin>>first>>ccw>>reveal>>result>>plies>>hex),"archive header");
  rules.ccw=ccw!=0;
  rules.marshal_reveals_flag=reveal==1;
  const ArchiveRows rows(decode_archive_tape(hex));
  expect_value(archive_first_seat(rows)==first,"archive first seat differs");
  ArchiveReview review;
  review.render_frames=false;
  init_state(review.state,rows.layouts,first,rules);
  Replay replay(job,id,fold,result,rules,roots,review.state);
  int i=0;
  const auto controls=[&] {
    while (i<rows.entries && rows.byte(rows.row(i))==245) {
      review.control(rows,rows.row(i),i+1,rules);
      ++i;
    }
  };
  controls();
  if (replay.history) {
    replay.history->after_control(review.state);
    if (replay.history->terminal) replay.history->terminal->after_control(review.state);
  }
  while (i<rows.entries) {
    const auto row=rows.row(i);
    expect_value(rows.byte(row)==95,"archive move missing");
    const auto before=review.state;
    const Move actual{static_cast<uint8_t>(rows.point(row+2)),static_cast<uint8_t>(rows.point(row+4))};
    replay.inspect(before,actual);
    review.play(rows,row,i+1,rules);
    ++i;
    controls();
    if (replay.history) replay.history->advance(before,review.state,review.last,rules);
  }
  expect_value(review.ended && review.captured_flag==kNone && int(review.state.result)==result &&
               review.state.ply==plies,"archive ending differs");
}

void iteration_replay(ReplayJob& job,int id,int fold,const std::vector<int>& roots,const Rules& rules) {
  uint64_t seed,opening;
  int first,result,plies;
  expect_value(bool(std::cin>>seed>>opening>>first>>result>>plies),"iteration header");
  Rng rng(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  uint64_t fingerprint=0;
  for (auto& row:layouts) generate_layout(row,rng);
  for (const auto& row:layouts) for (const int rank:row) fingerprint=mix_seed(fingerprint,rank+1);
  const int expected=rules.random_first_seat ? int(rng.below(kSeats)) : 0;
  expect_value(first==expected && opening==fingerprint && plies>0 && plies<=400,"iteration opening differs");
  State state;
  init_state(state,layouts,first,rules);
  Replay replay(job,id,fold,result,rules,roots,state);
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
    if (replay.history) replay.history->advance(before,state,event,rules);
  }
  const auto ending=state.result==Result::Ongoing && state.ply==400 ? Result::Truncated : state.result;
  expect_value(int(ending)==result && state.ply==plies,"iteration ending differs");
}

int replay(int argc,char** argv) {
  if (argc!=9) return 2;
  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);
  Rules human,dark,reveal;
  std::string error;
  if (!parse_rules(archive_review_rules(read_text(argv[1]),false),human,error) ||
      !parse_rules(read_text(argv[2]),dark,error) || !parse_rules(read_text(argv[3]),reveal,error)) return 3;
  const auto prior=load_opening_prior(argv[4]);
  const std::string mode=argv[5];
  if (!prior || (mode!="parity" && mode!="choose")) return 2;
  ReplayJob job{prior->weights,argv[6],std::stoull(argv[7]),mode=="parity"};
  if (!job.parity) job.policy=simulation_policy(argv[8]);
  int id,fold,count;
  char tag;
  while (std::cin>>tag>>id>>fold>>count) {
    expect_value(count>0 && count<=400 && fold>=0 && fold<=5,"invalid replay request");
    std::vector<int> roots(static_cast<size_t>(count));
    for (auto& ply:roots) expect_value(bool(std::cin>>ply),"selected root missing");
    expect_value(std::is_sorted(roots.begin(),roots.end()),"selected roots out of order");
    if (tag=='G') archive_replay(job,id,fold,roots,human);
    else if (tag=='D' || tag=='R') iteration_replay(job,id,fold,roots,tag=='D'?dark:reveal);
    else return 2;
    std::cout<<"D "<<id<<'\n';
    job.tick();
  }
  return std::cin.eof() ? 0 : 3;
}
}
