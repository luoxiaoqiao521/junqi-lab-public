#include "../core/state.h"
#include "../observe/filter.h"
#include "full_information_fixtures.h"
#include "k1_posterior_replay.h"
#include <iomanip>

using namespace jq;
using k1_replay::check_posterior;
using Counts=std::array<int,RankCount>;

namespace {
struct Exhaustive {
  Counts counts{};
  std::array<int,8> choices{};
  std::array<RankProbabilities,8> marginals{};
  std::array<RemainingCountLaw,RankCount> histogram{};
  double total=0;

  void visit(const SeatPosterior& query,size_t row,double weight) {
    if (row==query.unknown) {
      for (int r=Flag;r<RankCount;++r) if (counts[r]<query.ranks[r].on_board.minimum) return;
      for (int r=Flag;r<RankCount;++r) histogram[r][counts[r]]+=weight;
      for (size_t i=0;i<row;++i) marginals[i][choices[i]]+=weight;
      total+=weight;
      return;
    }
    for (int r=Flag;r<RankCount;++r) {
      const auto p=query.independent[row][r];
      if (!p || counts[r]>=query.ranks[r].on_board.maximum) continue;
      choices[row]=r;
      ++counts[r];
      visit(query,row+1,weight*p);
      --counts[r];
    }
  }
};

State fixture(uint64_t seed) {
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  Rng rng(seed);
  for (auto& layout:layouts) generate_layout(layout,rng);
  State state;
  init_state(state,layouts,0,Rules{});
  return state;
}

Counts visible_counts(const Observation& view,int seat) {
  Counts known{};
  for (int node=0;node<kNodes;++node)
    if (view.seat_at(node)==seat && view.rank_at(node)!=Unknown) ++known[view.rank_at(node)];
  return known;
}

double compare_exact(const OpeningPrior& prior,int test) {
  auto truth=fixture(310000+test);
  auto view=observe(truth,0);
  const int seat=1;
  OpeningMarks marks(view,true);
  int retained=0;
  const int wanted=test%9;
  for (int slot=0;slot<kPiecesPerSeat;++slot) {
    const int node=layout_slot_node(seat,(slot+test)%kPiecesPerSeat);
    if (slot>=20 && test%2) {
      view.seats[node]=kNone;
      if (slot%2) marks.removed[seat].add(1u<<truth.rank_at[node]);
    } else if (retained<wanted) ++retained;
    else view.ranks[node]=truth.rank_at[node];
  }
  const auto actual=seat_posterior(view,marks,seat,prior);
  const auto known=visible_counts(view,seat);
  expect_value(actual.unknown==size_t(wanted),"wrong small fixture size");
  check_posterior(actual,marks,view,known);
  Exhaustive oracle;
  oracle.counts=known;
  oracle.visit(actual,0,1);
  expect_value(oracle.total>0,"exhaustive reference has no support");
  double worst=0;
  for (size_t row=0;row<actual.unknown;++row) for (int r=Flag;r<RankCount;++r)
    worst=std::max(worst,std::abs(actual.posterior[row][r]-oracle.marginals[row][r]/oracle.total));
  for (int r=Flag;r<RankCount;++r) for (int k=0;k<=3;++k)
    worst=std::max(worst,std::abs(actual.ranks[r].count[k]-oracle.histogram[r][k]/oracle.total));
  return worst;
}

std::array<int,2> swap_enemy_ranks(State& truth,int target) {
  std::array<int,2> nodes{};
  int count=0;
  for (int slot=0;slot<kPiecesPerSeat;++slot) {
    const int node=layout_slot_node(target,slot),rank=truth.rank_at[node];
    const auto& cell=Board::get().node(node);
    if (cell.kind==NodeKind::HQ || rank<Engineer || (count && rank==truth.rank_at[nodes[0]])) continue;
    nodes[count++]=node;
    if (count==2) break;
  }
  expect_value(count==2,"isolation fixture has no compatible swap");
  std::swap(truth.rank_at[nodes[0]],truth.rank_at[nodes[1]]);
  std::swap(truth.rank_of[truth.id_at[nodes[0]]],truth.rank_of[truth.id_at[nodes[1]]]);
  return nodes;
}

void hidden_swap(const OpeningPrior& prior,int test) {
  auto a=fixture(520100+test);
  auto b=a;
  const int viewer=test%kSeats;
  const auto foe=swap_enemy_ranks(b,(viewer+1)%kSeats);
  const auto mate=swap_enemy_ranks(b,(viewer+2)%kSeats);
  auto av=observe(a,viewer),bv=observe(b,viewer);
  const OpeningMarks am(observe(a,kNone),true),bm(observe(b,kNone),true);
  expect_value(same_observation(av,bv) && am.ranks==bm.ranks,"isolation fixture changed public inputs");
  for (int target=0;target<kSeats;++target) {
    const auto left=seat_posterior(av,am,target,prior),right=seat_posterior(bv,bm,target,prior);
    check_posterior(left,am,av,visible_counts(av,target));
    expect_value(left.nodes==right.nodes && left.posterior==right.posterior && left.unknown==right.unknown &&
                 left.independent==right.independent && left.used_matching_fallback==right.used_matching_fallback,
                 "hidden swap changed posterior");
    for (int r=Flag;r<RankCount;++r)
      expect_value(left.ranks[r].count==right.ranks[r].count && left.ranks[r].expected==right.ranks[r].expected &&
                   left.ranks[r].on_board.minimum==right.ranks[r].on_board.minimum &&
                   left.ranks[r].on_board.maximum==right.ranks[r].on_board.maximum,"hidden swap changed summary");
  }
  for (const auto pair:{foe,mate}) {
    av.ranks[pair[0]]=a.rank_at[pair[0]];
    bv.ranks[pair[0]]=b.rank_at[pair[0]];
    const int target=av.seat_at(pair[0]);
    expect_value(seat_posterior(av,am,target,prior).posterior!=seat_posterior(bv,bm,target,prior).posterior,
                 "injected hidden rank did not change the matrix");
  }
}

Move fixture_move(int from,int to) {
  return {static_cast<uint8_t>(from),static_cast<uint8_t>(to)};
}

Observation apply_evidence(State& state,OpeningMarks& marks,Move move,Outcome expected) {
  state.to_move=state.seat_at[move.from];
  const auto before=observe(state,0);
  const Rules rules;
  expect_value(is_legal(state,move),"illegal hard-inference fixture move");
  const auto event=step(state,move,rules);
  expect_value(event.outcome==expected,"unexpected hard-inference fixture outcome");
  const auto after=observe(state,0);
  advance_contact_ranks(marks,before,after,move,event.outcome,rules);
  return after;
}

double marshal_at(const SeatPosterior& result,int node) {
  const auto row=std::find(result.nodes.begin(),result.nodes.begin()+result.unknown,node);
  expect_value(row!=result.nodes.begin()+result.unknown,"fixture target is missing from unknown rows");
  return result.posterior[row-result.nodes.begin()][Marshal];
}

void marshal_only_here(const Observation& view,const OpeningMarks& marks,int node,const OpeningPrior& prior) {
  expect_value(compatible_rank_mask(view,marks,node)==(1u<<Marshal),"existing evidence did not prove marshal");
  const auto posterior=seat_posterior(view,marks,1,prior);
  expect_value(posterior.marshal_present()==1,"marshal summary lost hard certainty");
  for (size_t i=0;i<posterior.unknown;++i)
    expect_value(posterior.posterior[i][Marshal]==double(posterior.nodes[i]==node),
                 "marshal row lost a hard 0/1 inference");
}

void observed_corps_loss(const OpeningPrior& prior,int victim) {
  auto state=c5::two_flags();
  const auto move=fixture_move(c5::point(1,4,1),c5::point(1,4,0));
  c5::put(state,1,1,move.from,Marshal);
  c5::put(state,1,2,c5::point(1,3,0),Division);
  c5::put(state,victim,1,move.to,Corps);
  const auto before=observe(state,0);
  expect_value(before.rank_at(move.to)==(victim==0?Corps:Unknown),"fixture used the wrong teammate visibility");
  OpeningMarks marks(before,false);
  const auto after=apply_evidence(state,marks,move,Outcome::AttackerWins);
  if (victim==0) marshal_only_here(after,marks,move.to,prior);
  else {
    const auto mask=compatible_rank_mask(after,marks,move.to);
    const auto probability=marshal_at(seat_posterior(after,marks,1,prior),move.to);
    expect_value((mask&(1u<<Marshal)) && (mask&~(1u<<Marshal)) && probability>0 && probability<1,
                 "hidden teammate casualty incorrectly proved marshal");
  }
}

void immobile_or_marshal(const OpeningPrior& prior) {
  auto state=c5::two_flags();
  const auto move=fixture_move(c5::point(1,4,1),c5::point(1,4,0));
  c5::put(state,0,1,move.from,Corps);
  c5::put(state,1,1,move.to,Marshal);
  c5::put(state,1,2,c5::point(1,3,2),Division);
  OpeningMarks marks(observe(state,0),false);
  const auto after=apply_evidence(state,marks,move,Outcome::DefenderWins);
  expect_value(compatible_rank_mask(after,marks,move.to)==((1u<<Marshal)|(1u<<Mine)),
               "existing evidence did not yield the {marshal,mine} mask");
  const auto probability=marshal_at(seat_posterior(after,marks,1,prior),move.to);
  expect_value(probability>0 && probability<1,"ambiguous defender was already resolved");
  const auto leave=fixture_move(move.to,c5::point(1,3,0));
  const auto moved=apply_evidence(state,marks,leave,Outcome::Move);
  marshal_only_here(moved,marks,leave.to,prior);
}

void five_survivors(const OpeningPrior& prior) {
  auto state=c5::two_flags();
  const auto move=fixture_move(c5::point(1,4,1),c5::point(1,4,0));
  c5::put(state,1,1,move.from,Marshal);
  for (int i=0;i<3;++i) c5::put(state,1,i+2,c5::point(1,5,i+2),Mine);
  OpeningMarks marks(observe(state,0),false);
  for (int rank=Bomb;rank<Marshal;++rank)
    for (int i=0;i<kRankCount[rank];++i) marks.removed[1].add(1u<<rank);
  const auto after=apply_evidence(state,marks,move,Outcome::Move);
  constrain_rank_inventory(after,marks,1);
  const auto posterior=seat_posterior(after,marks,1,prior);
  expect_value(posterior.unknown==5 && posterior.mines()[3]==1 && posterior.ranks[Flag].count[1]==1,
               "known five-survivor stock was softened");
  marshal_only_here(after,marks,move.to,prior);
}
}

int main() {
  try {
    OpeningPrior::Counts counts{};
    for (int slot=0;slot<kPiecesPerSeat;++slot) for (int r=Flag;r<RankCount;++r)
      if (deployment_rank_allowed(layout_slot_node(0,slot),r)) counts[slot][r]=(slot*23+r*71)%121;
    const OpeningPrior prior(counts,9);
    double maximum=0;
    for (int i=0;i<36;++i) maximum=std::max(maximum,compare_exact(prior,i));
    expect_value(maximum<=0.02,"small exact posterior accuracy exceeded 0.02");
    for (int i=0;i<16;++i) hidden_swap(prior,i);
    observed_corps_loss(prior,0);
    immobile_or_marshal(prior);
    five_survivors(prior);
    observed_corps_loss(prior,2);
    std::cout<<std::setprecision(12)<<"PASS exact 36/36 max error "<<maximum
             <<"; hidden swaps 16/16 and injected controls 16/16; hard inference 4/4\n";
    return 0;
  } catch (const std::exception& issue) {
    std::cerr<<issue.what()<<'\n';
    return 1;
  }
}
