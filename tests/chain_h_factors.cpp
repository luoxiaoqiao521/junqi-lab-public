#include "../sim/archive_review.h"
#include "../sim/public_reply_history.h"
#include "../sim/arena_development_turn.h"
#include "../strategy/flag_objective.h"
#include "b1_bomb_opportunity.h"
#include "../sim/decision.h"
#include "k1_posterior_replay.h"
#include "bb_replay.h"
#include <iomanip>

using namespace jq;

namespace {
struct Rate {
  int hits=0, chances=0;
  void record(bool counts) { ++chances; hits+=counts; }
};

struct Factors {
  Rate formation, recognize, probe, bomb, flag, partner, formation_left, formation_right;
  void print() const {
    for (const Rate rate:{formation,recognize,probe,bomb,flag,partner,formation_left,formation_right})
      std::cout<<' '<<rate.hits<<' '<<rate.chances;
  }
};

bool informative_contact(int rank,unsigned support,Outcome result,const Rules& rules) {
  for (int opponent=Flag;opponent<RankCount;++opponent)
    if ((support&(1u<<opponent)) && resolve(rank,opponent,rules)!=result) return true;
  return false;
}

struct Measures {
  PublicReplyHistory history;
  const OpeningPrior* bomb_prior;
  std::array<BombOpportunity,kSeats> bombs{};
  std::array<Factors,kSeats> seats{};
  std::array<int,kSeats> contact_turn{-100,-100,-100,-100};
  std::array<int,kSeats> contact_seat{kNone,kNone,kNone,kNone};

  explicit Measures(const State& opening,const OpeningPrior* prior) : history(opening,true),bomb_prior(prior) {
    const auto& board=Board::get();
    for (int point=0;point<kNodes;++point) if (opening.rank_at[point]==Flag) {
      const auto& flag=board.node(point);
      const int front=board.seat_node(flag.seat,flag.r-1,flag.c);
      auto& side=seats[flag.seat];
      const bool mine=opening.rank_at[front]==Mine;
      side.formation.record(mine);
      (flag.c==1?side.formation_left:side.formation_right).record(mine);
    }
  }

  void contact(const State& before,const Observation& view,const StepInfo& event,const Rules& rules) {
    const int viewer=view.viewer;
    const int target=event.move.to, rank=view.rank_at(event.move.from);
    const unsigned support=compatible_rank_mask(view,history.marks(),target);
    const bool unique=support && !(support&(support-1));
    auto& row=seats[viewer];
    if (view.rank_at(target)==Unknown && support) {
      row.recognize.record(unique);
      if (!unique) row.probe.record(rank>=Engineer && rank<=Company &&
                                    informative_contact(rank,support,event.outcome,rules));
    }
    if (rank==Bomb) {
      const auto defender=before.rank_at[target];
      row.bomb.record(defender>=Corps && (event.outcome==Outcome::AttackerWins ||
                                        event.outcome==Outcome::BothRemoved));
    }
    contact_turn[viewer]=before.ply;
    contact_seat[viewer]=view.seat_at(target);
  }

  void opportunities(const State& before,const Observation& view,Move selected) {
    const int seat=view.viewer, mate=(seat+2)%kSeats;
    const bool pursuing=before.ply-contact_turn[mate]<=3;
    const unsigned enemies=occupied_enemies(view);
    const bool flag_visible=bool(view.revealed_flags&enemies);
    if (!pursuing && !flag_visible) return;
    std::vector<Move> legal;
    gen_moves(view,seat,legal);
    if (flag_visible) {
      const auto flag_target=[&](Move move){return view.rank_at(move.to)==Flag &&
                         view.seat_at(move.to)>=0 && (enemies&(1u<<view.seat_at(move.to)));};
      if (std::any_of(legal.begin(),legal.end(),flag_target)) seats[seat].flag.record(flag_target(selected));
    }
    if (pursuing) {
      const auto same_foe=[&](Move move){return view.seat_at(move.to)==contact_seat[mate];};
      if (std::any_of(legal.begin(),legal.end(),same_foe)) seats[seat].partner.record(same_foe(selected));
    }
  }

  void step(const State& before,const State& after,const StepInfo& event,const Rules& rules) {
    const auto view=observe(before,before.to_move);
    if (bomb_prior) {
      const int rank=before.rank_at[event.move.to];
      const bool removed_large=(rank==Corps || rank==Marshal) &&
          (event.outcome==Outcome::AttackerWins || event.outcome==Outcome::BothRemoved);
      bombs[view.viewer].record(view,history,*bomb_prior,event.move,removed_large);
    }
    opportunities(before,view,event.move);
    if (event.outcome!=Outcome::Move) contact(before,view,event,rules);
    history.advance(before,after,event,rules);
  }
};

void print(int id,int outcome,int plies,const Measures& metrics) {
  std::cout<<id<<' '<<outcome<<' '<<plies;
  for (const auto& seat:metrics.seats) seat.print();
  if (metrics.bomb_prior)
    for (const auto& seat:metrics.bombs) seat.print(std::cout);
  std::cout<<'\n';
}

std::array<int,RankCount> material_balance(const State& board) {
  std::array<int,RankCount> balance{};
  for (int node=0;node<kNodes;++node)
    if (board.seat_at[node]>=0) balance[board.rank_at[node]]+=team_of(board.seat_at[node])==0 ? 1 : -1;
  return balance;
}

static bool diagnostic=false;  // --seat-posterior-diag: K2 diagnosis rows instead of K1 rows
static bool bb_fit=false;
static std::optional<bb_replay::Model> bb_model;

void score_root(k1_replay::Scoring& posterior,const State& truth,const Observation& view,
                const OpeningMarks& marks,const OpeningPrior& prior,int index,const BehaviourHistory& behaviour) {
  if (bb_model) {
    const BehaviourEvidence evidence{behaviour,(*bb_model)[index]};
    posterior.evaluate(truth,view,marks,prior,index,&evidence);
  } else posterior.evaluate(truth,view,marks,prior,index);
}

void print_posterior(const k1_replay::Scoring& scorer,int id,int result,int plies) {
  if (diagnostic || bb_model) scorer.print_diagnostic(id,result,plies,bb_model.has_value());
  else scorer.print(id,result,plies);
}

void archive(int id,Rules rules,const OpeningPrior* prior,bool read_material,bool score_posterior) {
  int first, ccw, reveal, result, plies;
  std::string hex;
  if (!(std::cin>>first>>ccw>>reveal>>result>>plies>>hex)) throw std::runtime_error("archive input");
  rules.ccw=ccw!=0;
  rules.marshal_reveals_flag=reveal==1;
  const ArchiveRows rows(decode_archive_tape(hex));
  expect_value(archive_first_seat(rows)==first,"H1 opening seat differs");
  ArchiveReview review;
  review.render_frames=false;
  init_state(review.state,rows.layouts,first,rules);
  Measures metrics(review.state,prior);
  k1_replay::Scoring posterior;
  BehaviourHistory behaviour;
  bb_replay::FitCounts fit;
  std::optional<std::array<int,RankCount>> balance;
  for (int i=0;i<rows.entries;++i) {
    const auto row=rows.row(i);
    if (rows.byte(row)==95) {
      const auto before=review.state;
      if (read_material && before.ply==80) balance=material_balance(before);
      const int index=k1_replay::checkpoint(before.ply);
      if (score_posterior && index>=0) {
        const auto view=observe(before,before.to_move);
        if (bb_fit) fit.evaluate(before,view,behaviour,index);
        else score_root(posterior,before,view,metrics.history.public_support(view),*prior,index,behaviour);
      }
      review.play(rows,row,i+1,rules);
      if (bb_fit || bb_model) behaviour.advance(review.last.move,review.last.outcome,observe(review.state,kNone));
      if (score_posterior && !bb_fit) metrics.history.advance(before,review.state,review.last,rules);
      else if (!read_material && !bb_fit) metrics.step(before,review.state,review.last,rules);
    } else {
      expect_value(rows.byte(row)==245,"H1 control differs");
      review.control(rows,row,i+1,rules);
      if (bb_fit || bb_model) behaviour.retain(observe(review.state,kNone));
      if (!read_material && !bb_fit) metrics.history.after_control(review.state);
    }
  }
  expect_value(review.ended && review.captured_flag==kNone && int(review.state.result)==result &&
               review.state.ply==plies,"H1 ending differs");
  if (bb_fit) return fit.print(id,result,plies);
  if (score_posterior) return print_posterior(posterior,id,result,plies);
  if (!read_material) return print(id,result,plies,metrics);
  std::cout<<id<<' '<<result<<' '<<plies;
  if (balance) for (int value:*balance) std::cout<<' '<<value;
  std::cout<<'\n';
}

std::array<int,8> public_row(int ply,const StepInfo& event) {
  const auto out=arena_public_event(ply,event);
  return {out.ply,out.actor,out.from,out.to,out.collision,out.reveal,out.retired,out.skipped};
}

void iteration(int id,const Rules& rules,const OpeningPrior* prior,bool score_posterior) {
  uint64_t seed, opening;
  int result, plies, first;
  if (!(std::cin>>seed>>opening>>first>>result>>plies)) throw std::runtime_error("iteration input");
  Rng rng(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  uint64_t fingerprint=0;
  for (auto& row:layouts) generate_layout(row,rng);
  for (const auto& row:layouts) for (int rank:row) fingerprint=mix_seed(fingerprint,rank+1);
  const int expected_first=rules.random_first_seat?int(rng.below(kSeats)):0;
  expect_value(first==expected_first && opening==fingerprint && plies>0 && plies<=400,
               "T1 reconstructed opening differs");
  State state;
  init_state(state,layouts,first,rules);
  Measures metrics(state,prior);
  std::optional<DecisionHistory> live;
  if (score_posterior) live.emplace(state,simulation_policy("flag-route-belief"),rules);
  k1_replay::Scoring posterior;
  BehaviourHistory behaviour;
  for (int i=0;i<plies;++i) {
    std::array<int,8> stored{};
    for (auto& n:stored) if (!(std::cin>>n)) throw std::runtime_error("iteration action sequence");
    expect_value(stored[1]==state.to_move && stored[2]>=0 && stored[2]<kNodes &&
                 stored[3]>=0 && stored[3]<kNodes,"T1 action shape differs");
    const Move action{static_cast<uint8_t>(stored[2]),static_cast<uint8_t>(stored[3])};
    const State before=state;
    expect_value(state.result==Result::Ongoing && is_legal(state,action),"T1 replayer rejected action");
    const int index=k1_replay::checkpoint(before.ply);
    if (live && index>=0)
      score_root(posterior,before,observe(before,before.to_move),live->marks(),*prior,index,behaviour);
    const auto event=step(state,action,rules);
    expect_value(stored==public_row(state.ply,event),"T1 event differs from native replay");
    if (bb_model) behaviour.advance(action,event.outcome,observe(state,kNone));
    if (live) live->advance(before,state,event,rules);
    else metrics.step(before,state,event,rules);
  }
  const auto ending=state.result==Result::Ongoing && state.ply==400?Result::Truncated:state.result;
  expect_value(int(ending)==result && state.ply==plies,"T1 ending differs");
  if (score_posterior) print_posterior(posterior,id,result,plies);
  else print(id,result,plies,metrics);
}
}

int main(int argc,char** argv) {
  if (argc<4 || argc>6) return 2;
  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);
  try {
    std::string error;
    Rules human,dark,reveal;
    if (!parse_rules(archive_review_rules(read_text(argv[1]),false),human,error) ||
        !parse_rules(read_text(argv[2]),dark,error) || !parse_rules(read_text(argv[3]),reveal,error)) return 3;
    const bool read_material=argc==5 && std::string(argv[4])=="--material";
    const std::string mode=argc==6 ? argv[5] : "";
    diagnostic=mode=="--seat-posterior-diag";
    bb_fit=mode=="--seat-posterior-bb-fit";
    const bool score_bb=mode=="--seat-posterior-bb";
    const bool score_posterior=mode=="--seat-posterior" || diagnostic || bb_fit || score_bb;
    if (argc==6 && !score_posterior) return 2;
    const auto opening=load_opening_prior(argc>=5 && !read_material ? argv[4] : nullptr);
    if (score_posterior && !opening) return 2;
    if (score_bb) bb_model=bb_replay::read_model();
    const auto* prior=opening ? &opening->weights : nullptr;
    std::cout<<std::setprecision(17);
    char tag;
    int id;
    while (std::cin>>tag>>id) {
      if (tag=='G') archive(id,human,prior,read_material,score_posterior);
      else if (!read_material && !bb_fit && (tag=='D' || tag=='R'))
        iteration(id,tag=='R'?reveal:dark,prior,score_posterior);
      else return 4;
    }
    return std::cin.eof()?0:5;
  } catch (const std::runtime_error& issue) {
    if (argc==6 && std::string(argv[5]).rfind("--seat-posterior",0)==0) {
      // Only emit fixed messages from the posterior stages, never replay contents.
      std::cerr<<"K1 native replay failed\n";
    } else std::cerr<<(argc==5 ? "B1 native replay failed" : issue.what())<<'\n';
    return 6;
  }
}
