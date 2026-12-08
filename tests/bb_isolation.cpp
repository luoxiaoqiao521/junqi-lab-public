#include "../core/state.h"
#include "../observe/filter.h"
#include "../belief/seat_posterior.h"
#include <iostream>

using namespace jq;

namespace {
std::array<int,2> swap_hidden(State& state,int seat) {
  std::array<int,2> nodes{};
  size_t size=0;
  for (int slot=0;slot<kPiecesPerSeat;++slot) {
    const int node=layout_slot_node(seat,slot),rank=state.rank_at[node];
    if (rank<Engineer || Board::get().node(node).kind==NodeKind::HQ ||
        (size && rank==state.rank_at[nodes[0]])) continue;
    nodes[size++]=node;
    if (size==nodes.size()) break;
  }
  expect_value(size==nodes.size(),"BB fixture lacks a hidden swap");
  std::swap(state.rank_at[nodes[0]],state.rank_at[nodes[1]]);
  std::swap(state.rank_of[state.id_at[nodes[0]]],state.rank_of[state.id_at[nodes[1]]]);
  return nodes;
}

void isolation(const OpeningPrior& prior,const BehaviourLikelihood& fit,int test) {
  const Rules rules;
  const int viewer=test%kSeats, enemy=(viewer+1)%kSeats;
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  Rng rng(520100+test);
  for (auto& layout:layouts) generate_layout(layout,rng);
  State left;
  init_state(left,layouts,enemy,rules);
  auto right=left;
  const auto foe=swap_hidden(right,enemy);
  const auto ally=swap_hidden(right,(viewer+2)%kSeats);
  const auto start_left=observe(left,kNone),start_right=observe(right,kNone);
  expect_value(same_observation(start_left,start_right),"BB isolation starts with different public views");
  std::vector<Move> legal;
  legal_moves(left,legal);
  const auto selected=std::find_if(legal.begin(),legal.end(),[&](Move action) {
    return action.from!=foe[0] && action.from!=foe[1] && left.seat_at[action.to]==kNone;
  });
  expect_value(selected!=legal.end() && is_legal(right,*selected),"BB fixture lacks a shared quiet move");
  const auto move=*selected;
  const auto a=step(left,move,rules),b=step(right,move,rules);
  const auto public_left=observe(left,kNone),public_right=observe(right,kNone);
  expect_value(a.outcome==Outcome::Move && a.outcome==b.outcome && same_observation(public_left,public_right),
               "BB isolation has different public transitions");
  BehaviourHistory history_left,history_right;
  history_left.advance(move,a.outcome,public_left);
  history_right.advance(move,b.outcome,public_right);
  OpeningMarks marks_left(start_left,true),marks_right(start_right,true);
  advance_public_ranks(marks_left,start_left,public_left,move,a.outcome);
  advance_public_ranks(marks_right,start_right,public_right,move,b.outcome);
  auto av=observe(left,viewer),bv=observe(right,viewer);
  expect_value(same_observation(av,bv),"BB fixed actor observations differed");
  const BehaviourEvidence e1{history_left,fit},e2{history_right,fit};
  for (int target=0;target<kSeats;++target) {
    const auto x=seat_posterior(av,marks_left,target,prior,&e1);
    const auto y=seat_posterior(bv,marks_right,target,prior,&e2);
    expect_value(x.independent==y.independent && x.posterior==y.posterior && x.nodes==y.nodes,
                 "hidden swap changed BB posterior");
    for (int rank=Flag;rank<RankCount;++rank)
      expect_value(x.ranks[rank].count==y.ranks[rank].count && x.ranks[rank].expected==y.ranks[rank].expected,
                   "hidden swap changed BB inventory summary");
  }
  for (const auto& pair:{foe,ally}) {
    const int node=pair[0],target=av.seat_at(node);
    av.ranks[node]=left.rank_at[node];
    bv.ranks[node]=right.rank_at[node];
    expect_value(seat_posterior(av,marks_left,target,prior,&e1).posterior!=
                 seat_posterior(bv,marks_right,target,prior,&e2).posterior,"BB injected public rank had no effect");
  }
}

void transfer() {
  const auto& board=Board::get();
  const auto& rail=board.line(0);
  const auto from=rail[0],via=rail[2],to=rail[3],attacker=rail[4];
  Observation public_view{};
  std::fill_n(public_view.seats,kNodes,int8_t(kNone));
  public_view.seats[via]=1;
  BehaviourHistory history;
  history.advance({from,via},Outcome::Move,public_view);
  expect_value(history.cells(via)==std::array<int,3>{2,7,10},"BB lost long rail move");
  public_view.seats[via]=kNone;
  public_view.seats[to]=1;
  history.advance({via,to},Outcome::AttackerWins,public_view);
  expect_value(history.cells(to)==std::array<int,3>{4,8,10},"BB lost transferred attacker history");
  history.advance({attacker,to},Outcome::DefenderWins,public_view);
  expect_value(history.cells(to)==std::array<int,3>{4,8,11},"BB lost defender history");
  public_view.seats[to]=kNone;
  history.advance({attacker,to},Outcome::BothRemoved,public_view);
  expect_value(history.cells(to)==std::array<int,3>{0,7,10} &&
               history.cells(via)==history.cells(to),"BB kept history at an empty node");
}
}

int main() {
  try {
    transfer();
    const OpeningPrior prior(OpeningPrior::Counts{},9);
    BehaviourLikelihood fit{};
    for (auto& row:fit) row.fill(.5);
    fit[Marshal][1]=.95;
    fit[Marshal][2]=.95;
    BehaviourHistory history;
    RankProbabilities probabilities{};
    probabilities[Marshal]=probabilities[Engineer]=.5;
    fit[Marshal][0]=.8;
    BehaviourEvidence{history,fit}.condition(0,probabilities);
    expect_value(probabilities[Marshal]>.5 && probabilities[Mine]==0,
                 "BB likelihood failed to tilt weights inside hard support");
    for (int test=0;test<16;++test) isolation(prior,fit,test);
    std::cout<<"PASS BB history transfer, masked weighting, hidden swaps 16/16 and positive controls 16/16\n";
    return 0;
  } catch (const std::exception& problem) {
    std::cerr<<problem.what()<<'\n';
    return 1;
  }
}
