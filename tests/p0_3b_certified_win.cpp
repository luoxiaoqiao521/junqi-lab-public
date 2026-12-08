#include "../sim/replay.h"
#include "../sim/selfplay_arena_samples.h"
#include "full_information_fixtures.h"
#include "p0_3_ledger.h"

namespace {
using namespace p0;
using c5::point;

Move between(int from,int to) {return {static_cast<uint8_t>(from),static_cast<uint8_t>(to)};}

void play_common(State& a,State& b,DecisionHistory& left,DecisionHistory& right,Move move,const Rules& rules) {
  expect_value(is_legal(a,move) && is_legal(b,move),"illegal hidden-swap prefix move");
  const auto before_a=a,before_b=b;
  const auto first=step(a,move,rules),second=step(b,move,rules);
  expect_value(first.outcome==second.outcome && first.eliminated_mask==second.eliminated_mask &&
               first.revealed_mask==second.revealed_mask &&
               std::equal(first.exit_reason,first.exit_reason+kSeats,second.exit_reason) &&
               same_observation(observe(a,kNone),observe(b,kNone)),"hidden swap changed public prefix");
  left.advance(before_a,a,first,rules);
  right.advance(before_b,b,second,rules);
}

std::vector<char> encoded_sample(const DecisionScorer& scorer,Move move) {
  std::vector<char> bytes;
  arena_sample(bytes,scorer,move);
  return bytes;
}

void hidden_swap(int test,const Rules& rules,bool live) {
  const int actor=test%kSeats,enemy=(actor+1)%kSeats;
  const int flag=point(enemy,5,1),decoy=point(enemy,5,3);
  auto a=c5::two_flags(actor);
  c5::put(a,enemy,1,decoy,Platoon);
  c5::put(a,actor,1,point(enemy,4,1),Bomb);
  c5::put(a,actor,2,point(enemy,4,3),Bomb);
  c5::put(a,actor,3,point(actor,4,2),Regiment+test/8);
  c5::put(a,enemy,2,point(actor,4,1),Engineer);
  c5::put(a,enemy,3,point(enemy,0,0),Company+((test/4)%2));
  auto b=a;
  std::swap(b.rank_at[flag],b.rank_at[decoy]);
  std::swap(b.rank_of[b.id_at[flag]],b.rank_of[b.id_at[decoy]]);
  const auto mode=simulation_policy(live ? "flag-route-belief" : "flag-route-certified");
  DecisionHistory left(a,mode,rules),right(b,mode,rules);
  expect_value(left.terminal && right.terminal,"missing certified history fixtures");
  play_common(a,b,left,right,between(point(actor,4,2),point(actor,4,1)),rules);
  play_common(a,b,left,right,between(point(enemy,0,0),point(enemy,0,1)),rules);
  auto va=observe(a,actor),vb=observe(b,actor);
  expect_value(a.to_move==actor && same_observation(va,vb),"actor view changed under hidden swap");
  const auto support_a=live ? left.marks() : left.terminal->public_support(va);
  const auto support_b=live ? right.marks() : right.terminal->public_support(vb);
  expect_value(support_a.ranks==support_b.ranks &&
               review_taxonomy::rank_masks(va,&support_a)==review_taxonomy::rank_masks(vb,&support_b) &&
               (compatible_rank_mask(va,support_a,flag)&(1u<<Flag)) &&
               (compatible_rank_mask(va,support_a,decoy)&(1u<<Flag)),"flag swap is not publicly compatible");
  Rng ra(17200+test),rb=ra;
  Move ma,mb;
  const auto sa=game_scorer(va,rules,mode,&left),sb=game_scorer(vb,rules,mode,&right);
  expect_value(sa.certified_flag==kNone && sb.certified_flag==kNone &&
               sa.choose(ra,ma) && sb.choose(rb,mb) && ma==mb,"certified selection leaked hidden flag");
  const Move public_selected=ma;
  if (live) expect_value(encoded_sample(sa,ma)==encoded_sample(sb,mb),"arena row leaked a hidden flag");
  va.ranks[flag]=a.rank_at[flag];
  vb.ranks[decoy]=b.rank_at[decoy];
  expect_value(review_taxonomy::rank_masks(va,&support_a)!=review_taxonomy::rank_masks(vb,&support_b) &&
               game_scorer(va,rules,mode,&left).choose(ra,ma) &&
               game_scorer(vb,rules,mode,&right).choose(rb,mb) && ma.to==flag && mb.to==decoy,
               "truth-injecting controls should choose opposing HQs");
  if (live)
    expect_value(encoded_sample(game_scorer(va,rules,mode,&left),public_selected)!=
                 encoded_sample(game_scorer(vb,rules,mode,&right),public_selected),"arena row ignored injected truth");
}

void fixtures(const std::string& profile,bool live=false) {
  Rules rules;
  std::string error;
  expect_value(parse_rules(read_text(profile),rules,error),error.c_str());
  for (int test=0;test<16;++test) hidden_swap(test,rules,live);
  std::cout<<"PASS "<<(live ? "T1" : "P0-3b")
           <<" hidden swaps 16/16; truth-injecting controls 16/16; collision and quiet public prefix\n";
  if (live) std::cout<<"PASS arena sample hidden swaps 16/16; sample truth-injecting controls 16/16\n";
}

struct Totals {
  int roots=0, selected=0, flag_roots=0, certified=0, certified_roots=0, first_team=kNone;
};

void check_claim(const State& before,const Rules& rules,const DecisionScorer& scorer,Move move,Totals& totals) {
  if (scorer.certified_flag==kNone) return;
  ++totals.certified;
  expect_value(before.rank_at[scorer.certified_flag]==Flag,"certification excluded the true target rank");
  expect_value(move.to==scorer.certified_flag,"selection skipped a certified flag");
  auto after=before;
  step(after,move,rules);
  expect_value(after.result!=Result::Ongoing && settle(team_of(before.to_move),after.result)==Settlement::Win,
               "certified selected move did not win");
}

void check_root(const State& before,const Rules& rules,const DecisionScorer& scorer,Move move,
                const PublicReplyHistory& history,const std::string& seed,Totals& totals) {
  const auto known=review_taxonomy::public_support(before,history);
  const auto scan=classify(scorer.view,known,before.out,rules);
  if (!scan.hit[W1]) return;
  ++totals.roots;
  if (totals.first_team==kNone) totals.first_team=team_of(before.to_move);
  const bool selected=std::find(scan.winning_actions.begin(),scan.winning_actions.end(),move)!=scan.winning_actions.end();
  totals.selected+=selected;
  const bool flag=std::any_of(scan.winning_actions.begin(),scan.winning_actions.end(),[&](Move legal) {
    return compatible_rank_mask(scorer.view,known,legal.to)==(1u<<Flag);
  });
  totals.flag_roots+=flag;
  totals.certified_roots+=flag && selected;
  if (!flag) std::cout<<"NONFLAG "<<seed<<' '<<before.ply<<'\n';
}

void diagnose(const std::string& path) {
  const auto raw=read_text(path);
  const auto header=parse_json(raw.substr(0,raw.find('\n')));
  const auto seed=header.at("seed").str(), policy=header.at("policy").str();
  expect_value(policy=="flag-route" || policy=="flag-route-evidence","expected frozen P0-3 policy");
  Rules rules;
  const auto opening=replay_initial(header,rules);
  const auto legacy=simulation_policy(policy);
  const auto candidate=simulation_policy(policy=="flag-route" ? policy : "flag-route-certified");
  DecisionHistory history(opening,simulation_policy("flag-route-certified"),rules);
  Rng recorded(mix_seed(std::stoull(seed),1));
  Totals totals;
  replay(path,false,[&](const State& before,const StepInfo& event,const State& after) {
    const auto view=observe(before,before.to_move);
    auto probe=recorded;
    Move old_move,move;
    expect_value(game_scorer(view,rules,legacy,&history).choose(recorded,old_move) && old_move==event.move,
                 "frozen strategy no longer reproduces the archived choice");
    const auto scorer=game_scorer(view,rules,candidate,&history);
    expect_value(scorer.choose(probe,move),"probe has no choice");
    check_claim(before,rules,scorer,move,totals);
    check_root(before,rules,scorer,move,*history.terminal,seed,totals);
    history.advance(before,after,event,rules);
  });
  std::cout<<"ROOTS "<<policy<<' '<<seed<<' '<<totals.roots<<' '<<totals.selected<<' '
           <<totals.flag_roots<<' '<<totals.certified_roots<<' '<<totals.certified<<' '<<totals.first_team<<'\n';
}

struct LiveCounts {
  int plies=0, old_gaps=0, live_gaps=0, live_hq_bits=0, live_field_bits=0, stronger=0;
  int roots=0, old_direct=0, direct=0, guard=0, overlap=0, chosen=0;
};

void count_gaps(const Observation& view,const OpeningMarks& known,const OpeningMarks& old,
                const OpeningMarks& live,LiveCounts& counts) {
  std::vector<Move> moves;
  gen_moves(view,view.viewer,moves);
  std::bitset<kNodes> checked;
  bool old_gap=false, live_gap=false, stronger=false;
  for (auto move:moves) {
    if (!unknown_enemy_contact(view,move) || checked.test(move.to)) continue;
    checked.set(move.to);
    const auto available=compatible_rank_mask(view,known,move.to);
    const auto used=compatible_rank_mask(view,live,move.to);
    old_gap|=(compatible_rank_mask(view,old,move.to)&~available)!=0;
    const int wider=review_taxonomy::bit_count(used&~available);
    live_gap|=wider!=0;
    stronger|=(available&~used)!=0;
    if (Board::get().node(move.to).kind==NodeKind::HQ) counts.live_hq_bits+=wider;
    else counts.live_field_bits+=wider;
  }
  counts.old_gaps+=old_gap;
  counts.live_gaps+=live_gap;
  counts.stronger+=stronger;
}

void scan_live_root(const State& before,const Rules& rules,const DecisionHistory& old,
                    const DecisionHistory& live,Rng rng,LiveCounts& counts) {
  const auto view=observe(before,before.to_move);
  const auto known=review_taxonomy::public_support(before,*live.terminal);
  const auto scan=classify(view,known,before.out,rules);
  ++counts.plies;
  count_gaps(view,known,old.marks(),live.marks(),counts);
  if (!scan.hit[W1]) return;
  ++counts.roots;
  const auto direct=[&](const OpeningMarks& marks) {
    return std::any_of(scan.winning_actions.begin(),scan.winning_actions.end(),[&](Move move) {
      return compatible_rank_mask(view,marks,move.to)==(1u<<Flag);
    });
  };
  const bool pinned=direct(live.marks());
  const auto scorer=game_scorer(view,rules,simulation_policy("flag-route-belief"),&live);
  const bool guarded=scorer.certified_flag!=kNone;
  if (guarded) expect_value(before.rank_at[scorer.certified_flag]==Flag,"guard certified a nonflag");
  Move move;
  expect_value(scorer.choose(rng,move),"live W1 probe has no choice");
  counts.old_direct+=direct(old.marks());
  counts.direct+=pinned;
  counts.guard+=guarded;
  counts.overlap+=pinned && guarded;
  counts.chosen+=std::find(scan.winning_actions.begin(),scan.winning_actions.end(),move)!=scan.winning_actions.end();
}

void diagnose_live(const std::string& path) {
  const auto raw=read_text(path);
  const auto header=parse_json(raw.substr(0,raw.find('\n')));
  const auto seed=header.at("seed").str();
  expect_value(header.at("policy").str()=="flag-route-evidence","expected frozen evidence trajectory");
  Rules rules;
  const auto opening=replay_initial(header,rules);
  const auto legacy=simulation_policy("flag-route-evidence");
  DecisionHistory old(opening,legacy,rules),live(opening,simulation_policy("flag-route-belief"),rules);
  expect_value(live.terminal.has_value(),"missing frozen settlement guard");
  Rng recorded(mix_seed(std::stoull(seed),1));
  LiveCounts counts;
  replay(path,false,[&](const State& before,const StepInfo& event,const State& after) {
    auto probe=recorded;
    const auto view=observe(before,before.to_move);
    Move choice;
    expect_value(game_scorer(view,rules,legacy,&old).choose(recorded,choice) && choice==event.move,
                 "frozen evidence no longer reproduces the archived choice");
    scan_live_root(before,rules,old,live,probe,counts);
    old.advance(before,after,event,rules);
    live.advance(before,after,event,rules);
  });
  std::cout<<"LIVE "<<seed<<' '<<counts.plies<<' '<<counts.old_gaps<<' '<<counts.live_gaps<<' '
           <<counts.live_hq_bits<<' '<<counts.live_field_bits<<' '<<counts.stronger<<' '<<counts.roots<<' '
           <<counts.old_direct<<' '<<counts.direct<<' '<<counts.guard<<' '<<counts.overlap<<' '<<counts.chosen<<'\n';
}
}

int main(int argc,char** argv) {
  try {
    if (argc==3 && std::string(argv[1])=="--fixtures") fixtures(argv[2]);
    else if (argc==3 && std::string(argv[1])=="--live-fixtures") fixtures(argv[2],true);
    else if (argc>=3 && std::string(argv[1])=="--live") {
      for (int i=2;i<argc;++i) diagnose_live(argv[i]);
    }
    else {
      jq::expect_value(argc>=2,"provide frozen trajectory paths or --fixtures RULESET");
      for (int i=1;i<argc;++i) diagnose(argv[i]);
    }
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<"P0-3b FAIL "<<error.what()<<'\n';
    return 1;
  }
}
