#include "../full_information_fixtures.h"
#include "../../sim/search_player.h"
#include "../../sim/decision.h"
#include <iostream>

namespace {
using namespace jq;

constexpr uint64_t seed=648732;
constexpr tactical::Limits proof{4,35000};

uint8_t point(int seat,int row,int col) {
  return static_cast<uint8_t>(c5::point(seat,row,col));
}

struct Trap {
  std::array<State,2> roots;
  Move risky,draw;
  int left,right;
};

Trap make_trap(bool partner,bool reveal) {
  const int enemy=partner?3:1;
  const int concealed=partner?0:enemy;
  const Move risky{point(enemy,0,0),point(enemy,0,1)};
  const Move draw{risky.from,point(enemy,4,0)};
  Trap trap{{},risky,draw,point(concealed,5,1),point(concealed,5,3)};
  for (size_t i=0;i<trap.roots.size();++i) {
    auto& root=trap.roots[i];
    root=c5::empty_position();
    root.no_progress=2;
    c5::put(root,concealed,0,i==0?trap.left:trap.right,Flag);
    c5::put(root,concealed,6,i==0?trap.right:trap.left,Mine);
    c5::put(root,concealed,7,point(concealed,5,0),Mine);
    c5::put(root,concealed,8,point(concealed,5,4),Mine);
    const int clear=partner?enemy:0;
    c5::put(root,clear,0,point(clear,5,1),Flag);
    c5::put(root,0,1,risky.from,partner?(reveal?Marshal:Regiment):Bomb);
    c5::put(root,0,2,point(enemy,5,2),Division);
    c5::put(root,0,3,point(0,1,1),Engineer);
    c5::put(root,enemy,1,risky.to,partner?Bomb:(reveal?Marshal:Regiment));
    c5::put(root,enemy,2,point(enemy,1,3),Battalion);
    if (partner) {
      root.flag_revealed[enemy]=true;
      c5::put(root,2,0,point(2,5,1),Flag);
      c5::put(root,2,1,point(0,4,2),Bomb);
      c5::put(root,enemy,3,point(0,4,1),Company);
      c5::put(root,enemy,4,point(0,4,3),Company);
    }
  }
  return trap;
}

State advance(State state,Move action,const Rules& rules) {
  expect_value(is_legal(state,action),"HB fusion fixture move is illegal");
  step(state,action,rules);
  return state;
}

OpeningMarks support(const Trap& trap) {
  const auto& root=trap.roots.front();
  auto marks=OpeningMarks(observe(root,kNone),false);
  for (int node=0;node<kNodes;++node)
    if (root.seat_at[node]>=0) marks.ranks[node]=1u<<root.rank_at[node];
  marks.ranks[trap.left]=marks.ranks[trap.right]=(1u<<Flag)|(1u<<Mine);
  return marks;
}

Move hidden_choice(const Observation& view,const OpeningMarks& marks,const Rules& rules,
                   const std::vector<Move>& choices) {
  const DecisionScorer t1(view,rules,simulation_policy("flag-route-belief"),&marks);
  const auto score=[&](Move move){return t1.score(move).total();};
  expect_value(score(choices[0])!=score(choices[1]),"HB T1 trap failed to engage a strict score");
  Rng rng(seed);
  Move selected;
  expect_value(preferred_move(choices,rng,selected,score),"HB T1 trap has no choice");
  return selected;
}

struct PartnerReply { Observation view; Move selected; };

std::vector<PartnerReply> verify_rt_hidden(const State& root,const OpeningMarks& marks,const Rules& rules,
                                          const std::vector<Move>& choices,const RolloutConfig& config,bool partner) {
  const auto view=observe(root,root.to_move);
  const auto mode=simulation_policy("flag-route-belief");
  DecisionHistory prefix(root,SimulationPolicy{},rules);
  static_cast<PublicReplyHistory&>(prefix)=PublicReplyHistory(observe(root,kNone),false,true);
  const_cast<OpeningMarks&>(prefix.marks())=marks;
  prefix.behaviour.emplace();
  const OpeningPrior prior(OpeningPrior::Counts{},9);
  std::vector<PartnerReply> replies;
  const auto next=[&](const Observation& actor,const DecisionHistory& branch,Rng& rng,Move& move) {
    expect_value(actor.viewer==actor.turn,"RT trap received the wrong actor's observation");
    for (int node=0;node<kNodes;++node) {
      const int owner=actor.seat_at(node);
      if (owner>=0 && owner!=actor.viewer && actor.rank_at(node)!=Unknown)
        expect_value(actor.rank_at(node)==Flag && (actor.revealed_flags&(1u<<owner)),
                     "RT trap continuation received a concealed identity");
    }
    const bool chose=game_scorer(actor,rules,mode,&branch,&prior).choose(rng,move);
    if (chose && partner && actor.viewer==(root.to_move+2)%kSeats && actor.ply==root.ply+1)
      replies.push_back({actor,move});
    return chose;
  };
  RolloutTrace trace;
  Rng rng(seed);
  Move selected;
  const auto score=[&](Move move){return DecisionScorer(view,rules,mode,&marks).score(move).total();};
  const RolloutTeacherHook rt{&config,&trace};
  expect_value(rt.select(view,rules,&prior,prefix,choices,rng,selected,next,score),"HB RT chooser did not engage");
  // The root of the partner trap owns the concealed flag. Its partner must not learn that flag.
  if (trace.distinct<(partner ? 1u : 2u) || trace.candidates.size()!=2 || !(selected==choices[1])) {
    std::cerr<<"RT trap distinct="<<trace.distinct<<", candidates="<<trace.candidates.size()
             <<", selected-safe="<<(selected==choices[1])<<", difference="<<trace.difference
             <<", lower="<<trace.lower<<'\n';
    throw std::runtime_error("HB RT chooser must compare both hidden worlds and select B");
  }
  return replies;
}

void verify_rt_proof(const Observation& view,const OpeningMarks& marks,const Rules& rules,
                     const std::vector<Move>& certified,const RolloutConfig& config) {
  Rng rng(seed);
  Move selected;
  auto scorer=DecisionScorer(view,rules,simulation_policy("rt-flag-route-belief",&config),&marks);
  scorer.rollout.config=&config;
  expect_value(scorer.choose(rng,selected) && std::find(certified.begin(),certified.end(),selected)!=certified.end(),
               "HB RT positive control missed the public proof");
}

void verify_partner_replies(const std::vector<PartnerReply>& left,const std::vector<PartnerReply>& right) {
  expect_value(!left.empty() && left.size()==right.size(),"HB RT did not reach both hidden partner continuations");
  for (size_t i=0;i<left.size();++i)
    expect_value(same_observation(left[i].view,right[i].view) && left[i].selected==right[i].selected,
                 "HB RT partner action changed with the root's concealed flag");
}

Move known_fusion(const Observation& view,const OpeningMarks& marks,const Rules& rules,
                  const std::vector<Move>& choices) {
  SearchPlayerConfig config;
  config.sampling={4,16,2048};
  config.screening={2,4000};
  config.followup={4,300000};
  for (auto& fold:config.models) for (auto& checkpoint:fold)
    for (auto& rank:checkpoint) rank.fill(1);
  auto shared=view;
  shared.viewer=kNone;
  for (int node=0;node<kNodes;++node)
    if (shared.seat_at(node)==view.viewer && (shared.rank_at(node)!=Flag ||
        !(view.revealed_flags&(1u<<view.viewer)))) shared.ranks[node]=Unknown;
  PublicEvidenceHistory history(shared,false,true);
  // Seed the fixture's public support assumptions into a mutable history.
  const_cast<OpeningMarks&>(history.marks())=marks;
  const BehaviourHistory behaviour;
  const SearchPlayerHook hook{&config,&history,&behaviour};
  Rng rng(seed);
  Move selected;
  expect_value(hook.select(view,rules,nullptr,choices,rng,selected,[](Move){return 0;}),
               "HB known fusion J2 did not engage");
  return selected;
}

std::vector<Move> winning_followups(const State& state,const Rules& rules) {
  std::vector<Move> legal,wins;
  legal_moves(state,legal);
  for (const auto action:legal) {
    const auto outcome=tactical::analyze(advance(state,action,rules),rules,proof);
    if (outcome.value==1) wins.push_back(action);
  }
  return wins;
}

std::array<State,2> after_risky(const Trap& trap,const Rules& rules,bool partner) {
  std::array<State,2> after=trap.roots;
  for (auto& state:after) {
    expect_value(advance(state,trap.draw,rules).result==Result::Draw,"HB B is not a fixed draw");
    state=advance(state,trap.risky,rules);
    if (!partner) {
      std::vector<Move> replies;
      legal_moves(state,replies);
      expect_value(!replies.empty(),"HB concealed opponent has no reply");
      // Every reply must leave a forced win, including the root's proof line.
      for (const auto move:replies)
        expect_value(tactical::analyze(advance(state,move,rules),rules,proof).value==1,
                     "HB A does not win after an enemy reply");
      state=advance(state,replies.front(),rules);
    }
    expect_value(state.to_move==(partner?2:0) && state.result==Result::Ongoing,
                 "HB fork did not reach the intended follow-up seat");
  }
  return after;
}

void certify_protection(State state,Move protect,const Rules& rules,OpeningMarks marks,
                        const RolloutConfig* config=nullptr) {
  expect_value(is_legal(state,protect),"HB disclosed protection must be legal");
  const auto event=step(state,protect,rules);
  marks.advance(protect,event.outcome,observe(state,kNone));
  std::vector<Move> replies;
  legal_moves(state,replies);
  expect_value(!replies.empty(),"HB protection did not exercise an enemy reply");
  for (const auto move:replies) {
    auto after=state;
    auto evidence=marks;
    const auto reply=step(after,move,rules);
    if (after.result==Result::Team0Wins) continue;
    evidence.advance(move,reply.outcome,observe(after,kNone));
    expect_value(after.result==Result::Ongoing && after.to_move==0 &&
                 provable_team_win(observe(after,0),rules,&evidence).has_value(),
                 "HB T1 proof missed the win after disclosed partner protection");
    if (config) verify_rt_proof(observe(after,0),evidence,rules,winning_followups(after,rules),*config);
  }
}

void verify_trap(bool partner,Rules rules,bool deliberate_break,const RolloutConfig* config=nullptr) {
  rules.no_progress_limit=3;
  rules.ccw=true;
  rules.marshal_reveals_flag=true;
  rules.reset_on_capture_only=true;
  const auto trap=make_trap(partner,false), bright=make_trap(partner,true);
  const auto hidden=after_risky(trap,rules,partner), revealed=after_risky(bright,rules,partner);
  const char* name=partner?"partner-telepathy":"strategy-fusion";
  const auto view=[](const State& state){return observe(state,state.to_move);};
  expect_value(same_observation(view(hidden[0]),view(hidden[1])) &&
               !same_observation(view(revealed[0]),view(revealed[1])),
               "HB concealment or reveal control changed the wrong observation");
  const auto first=winning_followups(hidden[0],rules), second=winning_followups(hidden[1],rules);
  expect_value(!first.empty() && !second.empty() &&
               std::none_of(first.begin(),first.end(),[&](Move m) {
                 return std::find(second.begin(),second.end(),m)!=second.end();
               }),"HB A follow-ups do not require the distinguishing identity");
  OpeningMarks fork_marks(view(revealed[0]),false);
  for (int node=0;node<kNodes;++node) {
    if (revealed[0].seat_at[node]<0) continue;
    expect_value(revealed[0].seat_at[node]==revealed[1].seat_at[node],
                 "HB positive control changed the public footprint");
    fork_marks.ranks[node]=(1u<<revealed[0].rank_at[node])|(1u<<revealed[1].rank_at[node]);
  }
  for (size_t i=0;i<revealed.size();++i) {
    const auto seen=view(revealed[i]);
    const int flag=i==0?bright.left:bright.right;
    expect_value(seen.rank_at(flag)==Flag,"HB positive control did not reveal the identity by settlement");
    const auto wins=winning_followups(revealed[i],rules);
    expect_value(!wins.empty(),"HB no win certified after the legal reveal");
    if (!partner) {
      const auto certified=provable_team_win(seen,rules,&fork_marks);
      expect_value(certified && std::find(wins.begin(),wins.end(),*certified)!=wins.end(),
                   "HB public proof missed the newly visible flag");
      if (config) verify_rt_proof(seen,fork_marks,rules,wins,*config);
    } else {
      const Move protect{point(0,4,2),point(0,4,seen.rank_at(bright.left)==Flag?1:3)};
      expect_value(std::find(wins.begin(),wins.end(),protect)!=wins.end(),
                   "HB revealed partner flag did not certify the correct protection");
      certify_protection(revealed[i],protect,rules,fork_marks,config);
    }
  }
  const std::vector<Move> choices{trap.risky,trap.draw};
  const auto marks=support(trap);
  std::array<std::vector<PartnerReply>,2> replies;
  size_t variant=0;
  for (const auto& root:trap.roots) {
    const auto actor=view(root);
    const auto full=known_fusion(actor,marks,rules,choices);
    expect_value(full==trap.risky,"HB J2 no longer selects A; update the known-fusion register");
    const auto selected=deliberate_break ? full : hidden_choice(actor,marks,rules,choices);
    if (!(selected==trap.draw))
      throw std::runtime_error(std::string("HB ")+name+" hidden selector chose A");
    if (config) replies[variant]=verify_rt_hidden(root,marks,rules,choices,*config,partner);
    ++variant;
  }
  if (config && partner) verify_partner_replies(replies[0],replies[1]);
  if (config) std::cout<<"PASS RT "<<name<<": hidden chooser and legal reveal positive control\n";
  std::cout<<"PASS HB "<<name<<": T1 score B, known fusion J2 A, legal reveal positive control\n";
}
}

int main(int argc,char** argv) {
  try {
    if (argc<2 || argc>4) return 2;
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error) && rules.eliminate_exhausted_movers,
                 "HB fusion fixture requires the selfplay elimination rules");
    const auto break_mode=argc==3?std::string(argv[2]):"";
    std::optional<RolloutConfig> config;
    if (argc==4) {
      if (std::string(argv[2])!="--rt") return 2;
      config=parse_rollout_config(parse_json(read_text(argv[3])));
    }
    if (!break_mode.empty() && break_mode!="fusion" && break_mode!="partner") return 2;
    verify_trap(false,rules,break_mode=="fusion",config ? &*config : nullptr);
    verify_trap(true,rules,break_mode=="partner",config ? &*config : nullptr);
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
