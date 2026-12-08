#pragma once
#include "../full_information_fixtures.h"
#include "../../sim/tactical_search.h"
#include "../../belief/world_sampler.h"

namespace inv {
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

void sampler_proof(const Rules& rules,unsigned rounds) {
  const OpeningPrior prior(OpeningPrior::Counts{},9);
  const BehaviourHistory activity;
  BehaviourLikelihood likelihood;
  for (auto& row:likelihood) row.fill(1);
  const BehaviourEvidence behaviour{activity,likelihood};
  Rng generator(4103);
  unsigned claims=0;
  for (unsigned i=0;i<rounds;++i) {
    const int own=static_cast<int>(generator.below(4)), enemy=(own+1)%kSeats;
    const int column=i%2==0 ? 1 : 3;
    auto root=c5::empty_position();
    root.to_move=static_cast<int8_t>(own);
    root.ply=120;
    const int target=c5::point(enemy,5,column), other=c5::point(enemy,5,4-column);
    c5::put(root,own,0,c5::point(own,5,1),Flag);
    c5::put(root,own,2,c5::point(own,0,2),Platoon);
    c5::put(root,own,1,c5::point(enemy,4,column),static_cast<int>(Engineer+generator.below(Marshal-Engineer+1)));
    c5::put(root,enemy,0,target,Flag);
    c5::put(root,enemy,1,other,Mine);
    c5::put(root,enemy,2,c5::point(enemy,0,0),Platoon);
    const auto view=observe(root,own);
    OpeningMarks marks(view,false);
    marks.ranks[target]=i%3==0 ? (1u<<Flag)|(1u<<Mine) : 1u<<Flag;
    marks.ranks[other]=(1u<<Mine)|(1u<<Flag);
    marks.ranks[c5::point(enemy,0,0)]=all_evidence_ranks & ~((1u<<Flag)|(1u<<Mine));
    const auto proof=provable_team_win(view,rules,&marks);
    if (!proof) {
      expect_value(i%3==0,"known flag rejected");
      continue;
    }
    ++claims;
    const PublicEvidenceHistory history(observe(root,kNone),false,true);
    const auto worlds=sample_public_worlds(view,marks,history,prior,behaviour,Rng(generator.next()),{64,64,1000});
    expect_value(worlds.size()==64,"insufficient compatible worlds");
    for (const auto& world:worlds) {
      auto materialized=visible_terminal_board(world).value();
      expect_value(is_legal(materialized,*proof),"proof became illegal in compatible world");
      step(materialized,*proof,rules);
      if (materialized.result!=(team_of(own)==0 ? Result::Team0Wins : Result::Team1Wins)) {
        std::cerr<<"round="<<i<<" seat="<<own<<" move="<<int(proof->from)<<","<<int(proof->to)<<" pieces=";
        for (int n=0;n<kNodes;++n)
          if (world.seats[n]!=kNone) std::cerr<<n<<":"<<int(world.seats[n])<<":"<<int(world.ranks[n])<<" ";
        std::cerr<<"\n";
        throw std::runtime_error("sampled W1 counterexample");
      }
    }
  }
  std::cout<<"W1 roots="<<rounds<<" proofs="<<claims<<" sampled="<<64*claims<<"\n";
}

void random_tactical(const Rules& rules,int cases) {
  Checks results;
  Rng generator(10203);
  for (int i=0;i<cases;++i) {
    const int own=static_cast<int>(generator.below(4)), enemy=(own+1)%4;
    auto root=two_flags(own);
    const int distance=i%3;
    const int column=i%2==0 ? 1 : 3;
    const auto rank=[&] {return static_cast<int>(Engineer+generator.below(Marshal-Engineer+1));};
    put(root,own,1,point(enemy,4-distance,column),rank());
    put(root,enemy,1,point(enemy,0,column),rank());
    const auto result=analyze(root,rules,{2,300});
    check_claim(root,rules,result,results);
  }
  expect_value(results.win_claims>0 && results.zero_values>0,"TS sample lacks mixed proof coverage");
  std::cout<<"PASS TS seed=10203 cases="<<cases<<" wins="<<results.win_claims<<" losses="<<results.loss_claims
           <<" unknown="<<results.zero_values<<" replies="<<results.checked_replies<<"\n";
}

}
