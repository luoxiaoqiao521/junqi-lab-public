#include "../full_information_fixtures.h"
#include "replay.h"

namespace j2 {
using namespace jq;

constexpr uint64_t seed=20261207;

void exchange(State& state,int a,int b) {
  std::swap(state.rank_at[a],state.rank_at[b]);
  std::swap(state.rank_of[state.id_at[a]],state.rank_of[state.id_at[b]]);
}

void stock(const Observation& world) {
  for (int seat=0;seat<kSeats;++seat) {
    std::array<int,RankCount> counts{};
    for (int node=0;node<kNodes;++node) if (world.seat_at(node)==seat) {
      const auto rank=world.rank_at(node);
      expect_value(rank>=Flag && rank<RankCount,"sampling left an unknown rank");
      ++counts[rank];
    }
    expect_value(std::equal(counts.begin(),counts.end(),std::begin(kRankCount)),"world changed opening stock");
  }
}

void hidden_swaps(const Rules& rules,const SearchPlayerConfig& config) {
  const auto policy=simulation_policy("flag-route-search");
  const auto baseline=simulation_policy("flag-route-belief");
  const OpeningPrior prior(OpeningPrior::Counts{},9);
  const BehaviourHistory activity;
  const BehaviourEvidence bb{activity,config.models.back().front()};
  for (unsigned index=0;index<16;++index) {
    Rng setup(mix_seed(seed,index));
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    for (auto& row:layouts) generate_layout(row,setup);
    State first{};
    init_state(first,layouts,static_cast<int>(index%kSeats),rules);
    auto other=first;
    // Swap two freely deployable army ranks on the hidden ally or enemy seat.
    const int seat=(first.to_move+1+static_cast<int>(index%2))%kSeats;
    const int a=c5::point(seat,0,0), b=c5::point(seat,0,1);
    int alternate=b;
    for (int slot=1;slot<kPiecesPerSeat;++slot) {
      const int n=layout_slot_node(seat,slot);
      if (is_army(other.rank_at[n]) && other.rank_at[n]!=other.rank_at[a]) {alternate=n; break;}
    }
    expect_value(is_army(other.rank_at[a]) && is_army(other.rank_at[alternate]),"invalid opening swap");
    exchange(other,a,alternate);
    expect_value(!same_observation(observe(first,first.to_move,IdentityVisibility::AllIdentities),
                                 observe(other,other.to_move,IdentityVisibility::AllIdentities)),"inert truth swap");
    const auto view=observe(first,first.to_move), swapped=observe(other,other.to_move);
    expect_value(same_observation(view,swapped),"truth swap changed public information");
    const DecisionHistory first_history(first,policy,rules), other_history(other,policy,rules);
    const auto worlds=sample_public_worlds(view,first_history.marks(),first_history,prior,bb,Rng(index),config.sampling);
    const auto copies=sample_public_worlds(swapped,other_history.marks(),other_history,prior,bb,Rng(index),config.sampling);
    expect_value(worlds.size()==config.sampling.worlds && worlds.size()==copies.size(),"missing opening worlds");
    for (size_t i=0;i<worlds.size();++i) {
      stock(worlds[i]);
      expect_value(same_observation(worlds[i],copies[i]),"truth swap changed a sampled world");
      expect_value(first_history.check_candidate(view,first_history.marks(),worlds[i].ranks,
                   config.sampling.proof_nodes)==CaptureCompatibility::Consistent,"sample lacks public proof");
    }
    const auto scorer=game_scorer(view,rules,policy,&first_history,&prior);
    const auto swapped_scorer=game_scorer(swapped,rules,policy,&other_history,&prior);
    const auto control=game_scorer(view,rules,baseline,&first_history,&prior);
    Rng rng(index), swapped_rng(index), control_rng(index);
    Move move, changed, expected;
    std::vector<Move> candidates;
    scorer.candidates(candidates);
    expect_value(!scorer.search.select(view,rules,&prior,candidates,rng,move,[](Move) {return 0;}) && rng.s==index,
                 "quiet opening engaged search or consumed selection RNG");
    expect_value(scorer.choose(rng,move) && swapped_scorer.choose(swapped_rng,changed) &&
                 move==changed && rng.s==swapped_rng.s && is_legal(first,move) && is_legal(other,changed),
                 "truth swap changed a selected action or RNG");
    expect_value(control.choose(control_rng,expected) && expected==move && rng.s==control_rng.s &&
                 dump_json(decision_record(control,expected))==dump_json(decision_record(scorer,move)),
                 "quiet opening changed baseline output");
  }
}

void contact(const Rules& rules,const SearchPlayerConfig& config) {
  const OpeningPrior prior(OpeningPrior::Counts{},9);
  BehaviourHistory activity;
  const BehaviourEvidence bb{activity,config.models.back().front()};
  // On a one-quiet-move clock, the defender can draw after any failed flag attack.
  const auto fixture_rules=c5::oracle_rules(rules,1);
  for (unsigned index=0;index<16;++index) {
    const int own=static_cast<int>(index%kSeats), enemy=(own+1)%kSeats;
    auto first=c5::two_flags(own);
    const int a=c5::point(enemy,5,1), b=c5::point(enemy,5,3);
    c5::put(first,enemy,1,b,Mine);
    c5::put(first,enemy,2,c5::point(enemy,1,3),Platoon);
    c5::put(first,own,1,c5::point(enemy,4,1),Regiment);
    c5::put(first,own,2,c5::point(enemy,4,3),Regiment);
    auto other=first;
    exchange(other,a,b);
    const auto inspect=[&](const State& truth) {
      const auto view=observe(truth,own,IdentityVisibility::AllIdentities);
      const auto board=visible_terminal_board(view);
      expect_value(board && equivalent(tactical::analyze(truth,fixture_rules),tactical::analyze(*board,fixture_rules)),
                   "synthetic all-visible reconstruction differs");
      // Full views bypass sampling but go through the same tactical action loop.
      const PublicEvidenceHistory history(observe(truth,kNone),false,true);
      const SearchPlayerHook hook{&config,&history,&activity};
      std::vector<Move> moves;
      gen_moves(view,own,moves);
      Rng rng(index);
      Move chosen;
      expect_value(hook.select(view,fixture_rules,&prior,moves,rng,chosen,[](Move) {return 0;}),
                   "flag contact did not engage search");
      return chosen;
    };
    expect_value(inspect(first).to==a && inspect(other).to==b,"positive control did not follow the changed flag");
    const auto dark=observe(first,own);
    const PublicEvidenceHistory history(observe(first,kNone),false,true);
    const auto worlds=sample_public_worlds(dark,history.marks(),history,prior,bb,Rng(index),config.sampling);
    expect_value(worlds.size()==config.sampling.worlds,"small-seat exact sampling lost support");
    auto rejected=worlds.front();
    rejected.ranks[a]=rejected.ranks[b]=Flag;
    expect_value(history.check_candidate(dark,history.marks(),rejected.ranks,config.sampling.proof_nodes)==
                 CaptureCompatibility::Contradicted,"duplicated flag was accepted");
    auto no_proof=config.sampling;
    no_proof.proof_nodes=0;
    expect_value(sample_public_worlds(dark,history.marks(),history,prior,bb,Rng(index),no_proof).empty(),
                 "unproved sample reached search");
  }
}

void collision(const Rules& rules,const SearchPlayerConfig& config) {
  const OpeningPrior prior(OpeningPrior::Counts{},9);
  BehaviourHistory activity;
  const auto square=[](int row,int column) {return static_cast<uint8_t>(c5::point(2,row,column));};
  const Move hit{square(4,1),square(4,0)};
  auto state=c5::two_flags(0);
  state.to_move=1;
  c5::put(state,1,1,hit.from,Company);
  c5::put(state,2,0,square(5,1),Flag);
  c5::put(state,2,1,hit.to,Platoon);
  const auto before=observe(state,kNone);
  PublicEvidenceHistory history(before,true,true);
  const auto event=recorded_move(state,hit,rules);
  expect_value(event.outcome==Outcome::AttackerWins,"collision fixture did not preserve the attacker");
  state.to_move=0;
  const auto shared=observe(state,kNone), view=observe(state,0);
  history.advance(before,shared,hit,event.outcome,rules,false);
  activity.advance(hit,event.outcome,shared);
  const BehaviourEvidence bb{activity,config.models.back().front()};
  const auto worlds=sample_public_worlds(view,history.marks(),history,prior,bb,Rng(seed),config.sampling);
  expect_value(worlds.size()==config.sampling.worlds,"public collision exhausted compatible samples");
  for (const auto& world:worlds) {
    auto contradicted=world;
    contradicted.ranks[hit.to]=Bomb;
    expect_value(is_army(world.rank_at(hit.to)) && history.check_candidate(view,history.marks(),world.ranks,
                 config.sampling.proof_nodes)==CaptureCompatibility::Consistent &&
                 history.check_candidate(view,history.marks(),contradicted.ranks,
                 config.sampling.proof_nodes)==CaptureCompatibility::Contradicted,
                 "public collision accepted a surviving bomb");
  }
}
}

int main(int argc,char** argv) {
  try {
    if (argc>2) return j2::replay(argc,argv);
    if (argc!=2) return 2;
    jq::Rules rules;
    std::string error;
    jq::expect_value(jq::parse_rules(jq::read_text(argv[1]),rules,error),"invalid fixture rules");
    const auto& config=jq::search_configuration();
    j2::hidden_swaps(rules,config);
    j2::contact(rules,config);
    j2::collision(rules,config);
    std::cout<<"PASS hidden swaps 16/16, positive controls 16/16, stock, compatibility, quiet fallback\n";
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<(argc>2 ? "J2 native replay rejected" : error.what())<<'\n';
    return 1;
  }
}
