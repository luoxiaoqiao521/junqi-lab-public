#include "../sim/review_taxonomy.h"
#include "full_information_fixtures.h"
#include <iostream>

namespace {
using namespace jq;
using namespace jq::review_taxonomy;

struct SwapPair {
  State a,b;
};

SwapPair hidden_pair(int test,const Rules& rules) {
  int8_t layout[kSeats][kPiecesPerSeat]{};
  Rng rng(12065800+static_cast<uint64_t>(test));
  for (auto& row : layout) generate_layout(row,rng);
  const int actor=test%kSeats, opponent=(actor+1+2*(test/4%2))%kSeats;
  SwapPair pair;
  init_state(pair.a,layout,actor,rules);
  auto& ranks=layout[opponent];
  const auto lower=std::find(std::begin(ranks),std::end(ranks),Platoon);
  const auto higher=std::find(std::begin(ranks),std::end(ranks),Marshal);
  expect_value(lower!=std::end(ranks) && higher!=std::end(ranks),"swap fixture lacks two hidden ranks");
  std::iter_swap(lower,higher);
  expect_value(valid_layout(ranks),"swap violates opening rules");
  init_state(pair.b,layout,actor,rules);
  return pair;
}

void isolated_prefix(int test,const Rules& rules,const OpeningPrior& prior) {
  auto [a,b]=hidden_pair(test,rules);
  const int actor=a.to_move;
  ReviewHistory x(a,prior),y(b,prior);
  int tested=0;
  for (int ply=0;ply<9;++ply) {
    const auto view_a=observe(a,kNone),view_b=observe(b,kNone);
    expect_value(same_observation(view_a,view_b),"substituted public prefix diverged");
    std::vector<Move> legal;
    legal_moves(a,legal);
    const auto it=std::find_if(legal.begin(),legal.end(),[&](Move m) {
      return a.seat_at[m.to]<0 && is_legal(b,m);
    });
    expect_value(it!=legal.end(),"paired review fixture lacks a common quiet move");
    const Move move=*it;
    const State prev_a=a,prev_b=b;
    const auto ea=step(a,move,rules), eb=step(b,move,rules);
    const auto xa=x.advance(prev_a,a,ea,rules,nullptr), yb=y.advance(prev_b,b,eb,rules,nullptr);
    if (view_a.turn!=actor) continue;
    expect_value(same_observation(observe(prev_a,actor),observe(prev_b,actor)),
                 "hidden ranks leaked into the actor's observation");
    for (const auto* field : {"position_key","m_known","m_used","planning_error","human_planning_error",
                             "stock_planning_error","public_value_preserving"})
      expect_value(dump_json(xa.at(field))==dump_json(yb.at(field)),"hidden swap changed planning label or inputs");
    ++tested;
  }
  expect_value(tested>=3,"review isolation missed repeated roots");
}

State diagnostic_root(int actor,Move& chosen,Move& alternative) {
  const int enemy=(actor+1)%kSeats;
  auto root=c5::two_flags(actor);
  const int origin=c5::point(actor,5,2), contact=c5::point(actor,4,2), lock=c5::point(actor,5,3);
  c5::put(root,actor,1,origin,Regiment);
  c5::put(root,enemy,1,contact,Platoon);
  c5::put(root,enemy,2,lock,Marshal);
  chosen={static_cast<uint8_t>(origin),static_cast<uint8_t>(contact)};
  alternative={static_cast<uint8_t>(origin),static_cast<uint8_t>(lock)};
  return root;
}

void truth_positive(int test,const Rules& rules) {
  Move chosen,alternative;
  auto a=diagnostic_root(test%kSeats,chosen,alternative),b=a;
  const int other=b.id_at[chosen.to],higher=b.id_at[alternative.to];
  std::swap(b.rank_at[chosen.to],b.rank_at[alternative.to]);
  std::swap(b.rank_of[other],b.rank_of[higher]);
  expect_value(same_observation(observe(a,a.to_move),observe(b,b.to_move)) &&
               is_legal(a,chosen) && is_legal(b,chosen),"positive control changed observations or legality");
  const auto one=observe(a,a.to_move,IdentityVisibility::AllIdentities);
  const auto two=observe(b,b.to_move,IdentityVisibility::AllIdentities);
  const FlagObjective x(one),y(two);
  const auto false_label=[&](const FlagObjective& scorer,const Observation& view) {
    return scorer.score(view,alternative,rules).total()>scorer.score(view,chosen,rules).total();
  };
  expect_value(!false_label(x,one) && false_label(y,two),"truth-leaking control could not flip the label");
}

void category_controls(const Rules& rules) {
  OpeningPrior::Counts counts{};
  for (auto& slot : counts) slot[Platoon]=100;
  const OpeningPrior prior(counts,8);
  Move chosen,alternative;
  auto root=diagnostic_root(0,chosen,alternative);
  c5::put(root,2,0,c5::point(2,0,0),Engineer);
  const int target=root.id_at[chosen.to];
  root.rank_at[chosen.to]=root.rank_of[target]=Mine;
  root.ply=2;
  const auto view=observe(root,0);
  OpeningMarks strong(view,false);
  strong.ranks[chosen.to]=(1u<<Mine)|(1u<<Platoon);
  strong.ranks[alternative.to]=1u<<Marshal;
  strong.origin[chosen.to]=c5::point(1,4,2);
  auto after=root;
  const auto event=step(after,chosen,rules);
  const OpeningMarks next(observe(after,0),false);
  Masks known,used;
  const auto paid=finding(root,after,event,rules,strong,next,nullptr,prior,known,used);
  expect_value(paid.rank.extra_bits>0 && !paid.planning_error && paid.uncertainty_cost &&
               paid.mine==MineLabel::PricedIn && !paid.public_singletons,
               "positive uncertainty/negative planning fixture failed");
  strong.ranks[chosen.to]=1u<<Mine;
  strong.ranks[alternative.to]=1u<<Platoon;
  const auto avoid=finding(root,after,event,rules,strong,next,&strong,prior,known,used);
  expect_value(avoid.rank.extra_bits==0 && avoid.planning_error && !avoid.uncertainty_cost &&
               avoid.mine==MineLabel::Avoidable,"positive planning/negative gap fixture failed");
  expect_value(mine_label(true,Regiment,Outcome::DefenderWins,1u<<Platoon,2,-80,true,false)==MineLabel::Excluded &&
               mine_label(true,Regiment,Outcome::DefenderWins,1u<<Mine,1,-80,false,false)==MineLabel::Forced &&
               mine_label(true,Regiment,Outcome::DefenderWins,1u<<Mine,2,0,false,true)==MineLabel::Uncovered &&
               mine_label(true,Bomb,Outcome::BothRemoved,1u<<Mine,2,-20,true,false)==MineLabel::Uncovered &&
               mine_label(true,Engineer,Outcome::AttackerWins,1u<<Mine,2,24,false,false)==MineLabel::Uncovered &&
               mine_label(false,Regiment,Outcome::Move,0,4,0,false,false)==MineLabel::None,
               "mine taxonomy priority or role exclusion failed");
}

void oracle_controls(const Rules& profile) {
  const auto rules=c5::oracle_rules(profile,1);
  const auto root=c5::known_win();
  const auto view=observe(root,root.to_move);
  OpeningMarks pinned(view,false);
  for (int n=0;n<kNodes;++n) if (root.seat_at[n]>=0) pinned.ranks[n]=1u<<root.rank_at[n];
  std::vector<Move> legal;
  legal_moves(root,legal);
  const auto quiet=std::find_if(legal.begin(),legal.end(),[&](Move move){return root.seat_at[move.to]<0;});
  expect_value(quiet!=legal.end(),"oracle gate needs a losing-value quiet alternative");
  auto after=root;
  const auto event=step(after,*quiet,rules);
  const OpeningMarks next(observe(after,root.to_move),false);
  const OpeningPrior prior(OpeningPrior::Counts{},8);
  Masks known,used;
  const auto exact=finding(root,after,event,rules,pinned,next,&pinned,prior,known,used);
  expect_value(exact.public_singletons && exact.public_preserved==false && exact.truth_preserved==false &&
               exact.planning_error,"public singleton did not activate the exact override");
  pinned.ranks[c5::point(1,1,3)]|=1u<<Engineer;
  const auto hidden=finding(root,after,event,rules,pinned,next,&pinned,prior,known,used);
  expect_value(!hidden.public_singletons && !hidden.public_preserved && hidden.truth_preserved==false &&
               hidden.planning_error==hidden.rank.human_error,"hidden truth overrode the public planning label");
}

void plan_controls(const Rules& rules) {
  const auto root=c5::known_win();
  const auto view=observe(root,0,IdentityVisibility::AllIdentities);
  const auto masks=rank_masks(view,nullptr);
  const auto plan=flag_plan(view,masks,rules);
  StepInfo event{};
  expect_value(plan.min_hops==1 && !completed_flag_plan(view,masks,plan,event),
               "open flag route was prematurely settled");
  event.eliminated_mask=1u<<1;
  expect_value(completed_flag_plan(view,masks,plan,event),"retired flag target was treated as an open plan");
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==2,"usage: c5b_review_fixtures RULES");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error),"invalid review fixture rules");
    const OpeningPrior prior(OpeningPrior::Counts{},8);
    for (int test=0;test<16;++test) {
      isolated_prefix(test,rules,prior);
      truth_positive(test,rules);
    }
    category_controls(rules);
    oracle_controls(rules);
    plan_controls(rules);
    std::cout << "PASS C5b hidden substitution planning/keys 16/16, truth-positive controls 16/16\n"
              << "PASS C5b independent gap, planning and uncertainty, mine roles and residual, oracle gate\n";
    return 0;
  } catch (const std::exception& error) {
    std::cerr << "ERROR: " << error.what() << '\n';
    return 1;
  }
}
