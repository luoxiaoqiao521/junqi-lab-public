#include "../sim/config.h"
#include "../sim/decision.h"
#include "../sim/replay.h"
#include "../sim/public_policy_value_input.h"
#include "../sim/public_flag_reply.h"
#include "../sim/arena_protocol.h"

namespace {
using namespace jq;

struct Play {
  State state;
  std::array<PublicPrefix,kSeats> histories;
  std::array<Rng,kSeats> rng;

  Play(const State& start,uint64_t seed):state(start),
    histories{PublicPrefix(observe(start,0)),PublicPrefix(observe(start,1)),
              PublicPrefix(observe(start,2)),PublicPrefix(observe(start,3))},
    rng{Rng(mix_seed(seed,0)),Rng(mix_seed(seed,1)),Rng(mix_seed(seed,2)),Rng(mix_seed(seed,3))} {}

  PublicDecision decision(PublicEncoding encoding=PublicEncoding::Legacy) const {
    const int actor=state.to_move;
    return encode_public_decision(observe(state,actor),histories[actor].history(),direction,encoding);
  }

  StepInfo apply(Move move,const Rules& rules) {
    const auto before=state;
    expect_value(is_legal(state,move),"unexpected illegal generation choice");
    const auto event=step(state,move,rules);
    for (int seat=0;seat<kSeats;++seat)
      histories[seat].advance(observe(before,seat),observe(state,seat),move,event.outcome,
                              event.skipped_mask,event.eliminated_mask,rules);
    return event;
  }
  bool direction=true;
};

Play opening(uint64_t seed,const Rules& rules) {
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  Rng rng(seed);
  for (auto& layout:layouts) generate_layout(layout,rng);
  State state;
  init_state(state,layouts,rules.random_first_seat?int(rng.below(kSeats)):0,rules);
  Play result(state,seed);
  result.direction=rules.ccw;
  return result;
}

size_t choose(const PublicModel& model,const PublicDecision& input) {
  auto prediction=predict_public(model,input);
  expect_value(!prediction.policy.empty(),"empty public choice");
  return size_t(std::max_element(prediction.policy.begin(),prediction.policy.end())-prediction.policy.begin());
}

Move peer(Play& game,const Rules& rules,DecisionKind kind) {
  const auto view=observe(game.state,game.state.to_move);
  Move result{};
  expect_value(DecisionScorer(view,rules,kind).choose(game.rng[view.viewer],result),"missing peer action");
  return result;
}

Move move_for(Play& game,const Rules& rules,const PublicModel& model,int focal,DecisionKind rival) {
  if (game.state.to_move!=focal)
    return peer(game,rules,(game.state.to_move&1)==(focal&1)?DecisionKind::FlagRoute:rival);
  const auto input=game.decision(model.encoding);
  return input.legal[choose(model,input)];
}

int team_points(const State& state,int focal) {
  if (state.result==Result::Draw) return 1;
  if (state.result==Result::Truncated) return -1;
  return static_cast<int>(state.result)==1+(focal&1)?2:0;
}

int complete(Play game,const Rules& rules,const PublicModel& model,int focal,DecisionKind rival,int* plies=nullptr) {
  while (game.state.result==Result::Ongoing)
    game.apply(move_for(game,rules,model,focal,rival),rules);
  if (plies) *plies=game.state.ply;
  return team_points(game.state,focal);
}

PublicExample observed_lesson(PublicDecision input,int result) {
  return {std::move(input),0,float(std::max(0,result))*.5f,result>=0,false};
}

std::vector<PublicExample> lessons(const Rules& rules,const PublicModel& parent) {
  std::vector<PublicExample> dataset;
  int compared=0,truncated=0,withheld=0,optimism=0;
  for (int seed=0;seed<16;++seed) {
    auto game=opening(862500+seed,rules);
    int focal=seed%kSeats,last=0,probes=0;
    const auto rival=seed%2?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
    while (game.state.result==Result::Ongoing && game.state.ply<90 && probes<3) {
      const auto real=move_for(game,rules,parent,focal,rival);
      if (game.state.to_move==focal && game.state.ply>last+14) {
        auto variant=game;
        const auto other=peer(variant,rules,DecisionKind::TerminalHeuristic);
        if (!(real==other)) {
          last=game.state.ply;
          ++probes;
          ++compared;
          auto before=game;
          auto after=game;
          before.apply(real,rules); after.apply(other,rules);
          const int a=complete(std::move(before),rules,parent,focal,rival);
          const int b=complete(std::move(after),rules,parent,focal,rival);
          if (a<0 || b<0) ++truncated;
          if (a>=0) {
            // Keep the single-world counterfactual as a diagnostic only.
            withheld+=b>=0 && a!=b;
            optimism+=b>a;
            dataset.push_back(observed_lesson(game.decision(parent.encoding),a));
          }
        }
      }
      game.apply(real,rules);
    }
  }
  std::cout<<"LESSONS "<<compared<<' '<<truncated<<' '<<dataset.size()<<' '<<withheld<<' '<<optimism<<'\n';
  return dataset;
}

void compare(const Rules& rules,const PublicModel& parent,const PublicModel& child) {
  for (int seed=0;seed<12;++seed) {
    auto start=opening(862900+seed,rules);
    const int focal=seed%kSeats;
    const auto rival=(seed/4)%2?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
    auto identical=start;
    int changed=0;
    while (identical.state.result==Result::Ongoing) {
      const auto a=move_for(identical,rules,parent,focal,rival);
      if (identical.state.to_move==focal) {
        const auto input=identical.decision(child.encoding);
        if (!(a==input.legal[choose(child,input)])) { changed=identical.state.ply+1; break; }
      }
      identical.apply(a,rules);
    }
    int parent_plies=0,child_plies=0;
    const auto a=complete(start,rules,parent,focal,rival,&parent_plies);
    const auto b=complete(start,rules,child,focal,rival,&child_plies);
    std::cout<<"PAIR "<<seed<<' '<<changed<<' '<<a<<' '<<b<<' '<<parent_plies<<' '<<child_plies<<'\n';
  }
}

void verify_target_contract(const Rules& rules,const PublicModel& model) {
  const auto input=opening(863000,rules).decision(model.encoding);
  expect_value(input.legal.size()>1,"fixture requires a pair of legal actions");
  const auto loss=observed_lesson(input,0),draw=observed_lesson(input,1),win=observed_lesson(input,2);
  const auto missing=observed_lesson(input,-1);
  expect_value(loss.settled && draw.settled && win.settled && !missing.settled &&
               loss.team_return==0.f && draw.team_return==.5f && win.team_return==1.f &&
               !loss.has_policy && !draw.has_policy && !win.has_policy && !missing.has_policy,
               "generation must not assign a policy from a single world");
  auto updated=model;
  const auto shape=public_head_shape(model.encoding);
  const auto before=predict_public(model,input);
  expect_value(update_public_model(updated,win,.01f,PublicFit::ValueHead) &&
               std::equal(model.weights.begin(),model.weights.begin()+shape.value,updated.weights.begin()),
               "value-head fit changed the frozen policy or representation");
  const auto after=predict_public(updated,input);
  expect_value(before.policy==after.policy && after.value>before.value,"value fit changed policy or did not learn");
  const auto unchanged=updated.weights;
  expect_value(!update_public_model(updated,missing,.01f,PublicFit::ValueHead) && updated.weights==unchanged,
               "truncated actual trajectory produced an update");
  auto invalid=win;
  invalid.has_policy=true;
  bool rejected=false;
  try { update_public_model(updated,invalid,.01f,PublicFit::ValueHead); }
  catch (const std::invalid_argument&) { rejected=true; }
  expect_value(rejected && updated.weights==unchanged,"value-head fit accepted a strategy target");
  std::cout<<"TARGETS actual_parent_return value_head_isolated single_world_policy_abstains truncated_actual_masked\n";
}

void verify_limits(const Rules& rules,const PublicModel& model) {
  auto game=opening(863000,rules);
  const auto before=game.decision();
  const auto quiet=std::find_if(before.legal.begin(),before.legal.end(),[&](Move m) {
    return game.state.seat_at[m.to]==kNone;
  });
  expect_value(quiet!=before.legal.end(),"no quiet rule control");
  auto early=game;
  early.apply(*quiet,rules);
  game.state.no_progress=rules.no_progress_limit-1;
  const auto after=game.decision();
  expect_value(before.board==after.board && before.action==after.action,"quiet encoding changed");
  expect_value(predict_public(model,before).policy==predict_public(model,after).policy,"quiet alias lost");
  game.apply(*quiet,rules);
  expect_value(early.state.result==Result::Ongoing && game.state.result==Result::Draw,
               "quiet control did not distinguish natural draw");
  Observation view;
  std::fill_n(view.seats,kNodes,int8_t(kNone));
  std::fill_n(view.ranks,kNodes,int8_t(Unknown));
  view.seats[20]=view.seats[24]=0;
  view.ranks[20]=Platoon;
  view.ranks[24]=Marshal;
  const auto pair=encode_public_decision(view,PublicHistory{},rules.ccw);
  for (const auto move:{Move{20,21},Move{20,23},Move{24,21},Move{24,23}})
    expect_value(std::find(pair.legal.begin(),pair.legal.end(),move)!=pair.legal.end(),"illegal alias control");
  const auto a=pv_action(view,Move{20,21}),b=pv_action(view,Move{20,23});
  const auto c=pv_action(view,Move{24,21}),d=pv_action(view,Move{24,23});
  for (int i=0;i<pv_action_width;++i)
    expect_value(std::abs((a[i]-b[i])-(c[i]-d[i]))<1e-5f,"action shape differs");
  std::cout<<"ALIASES quiet_counter additive_origin_target_order\n";
}

struct RootProbe {
  Play position;
  Move actual, alternative;
  int priority;
};

struct PrefixStep {
  StepInfo event;
  Observation after;
};

int public_urgency(const Observation& view,Move actual,Move alternative) {
  const int targets[]={actual.to,alternative.to};
  int priority=0;
  if (std::any_of(std::begin(targets),std::end(targets),[&](int n){return view.seat_at(n)>=0;}))
    priority=1;
  for (int flag=0;flag<kNodes;++flag) {
    if (view.rank_at(flag)!=Flag) continue;
    const bool friendly=(view.seat_at(flag)&1)==(view.viewer&1);
    if (!friendly && (actual.to==flag || alternative.to==flag)) return 4;
    if (!friendly) continue;
    for (auto n:Board::get().road(flag)) {
      const int owner=view.seat_at(n);
      if (owner>=0 && (owner&1)!=(view.viewer&1))
        priority=std::max(priority,actual.to==n || alternative.to==n ? 3 : 2);
    }
  }
  return priority;
}

std::vector<RootProbe> public_roots(Play game,const Rules& rules,const PublicModel& parent,
                                   int focal,DecisionKind rival,std::vector<PrefixStep>* prefix=nullptr) {
  std::vector<RootProbe> rows;
  while (game.state.result==Result::Ongoing && game.state.ply<90) {
    const auto actual=move_for(game,rules,parent,focal,rival);
    if (game.state.to_move==focal) {
      auto heuristic=game;
      const auto alternative=peer(heuristic,rules,DecisionKind::TerminalHeuristic);
      if (!(actual==alternative)) {
        const auto view=observe(game.state,focal);
        rows.push_back({game,actual,alternative,public_urgency(view,actual,alternative)});
      }
    }
    const auto event=game.apply(actual,rules);
    if (prefix) prefix->push_back({event,observe(game.state,focal)});
  }
  return rows;
}

bool same_public_event(const StepInfo& a,const StepInfo& b) {
  return a.seat==b.seat && a.outcome==b.outcome && a.revealed_mask==b.revealed_mask &&
         a.skipped_mask==b.skipped_mask && a.eliminated_mask==b.eliminated_mask &&
         a.end_reason==b.end_reason &&
         std::equal(std::begin(a.exit_reason),std::end(a.exit_reason),std::begin(b.exit_reason));
}

bool replay_generated_prefix(Play& world,const std::vector<PrefixStep>& prefix,
                             const RootProbe& root,const Rules& rules,int focal) {
  for (int i=0;i<root.position.state.ply;++i) {
    const auto& frame=prefix.at(i);
    if (world.state.result!=Result::Ongoing || world.state.to_move!=frame.event.seat ||
        !is_legal(world.state,frame.event.move)) return false;
    const auto event=world.apply(frame.event.move,rules);
    if (!same_public_event(event,frame.event) ||
        !same_observation(frame.after,observe(world.state,focal))) return false;
  }
  const auto a=root.position.decision(PublicEncoding::ActionInteraction);
  const auto b=world.decision(PublicEncoding::ActionInteraction);
  expect_value(a.board==b.board && a.legal==b.legal && a.action==b.action,"compatible prefix changed model input");
  world.rng=root.position.rng;
  return true;
}

std::vector<Play> strict_generated_worlds(const Play& start,const std::vector<PrefixStep>& prefix,
    const RootProbe& root,const Rules& rules,int focal,uint64_t seed,int& attempts,int& matched) {
  std::vector<Play> worlds{root.position};
  Rng probe(seed);
  for (;attempts<96 && worlds.size()<3;++attempts) {
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    for (int seat=0;seat<kSeats;++seat)
      std::copy_n(start.state.rank_of+seat*kPiecesPerSeat,kPiecesPerSeat,layouts[seat]);
    for (int i=0;i<attempts%3+1;++i) {
      const int seat=(focal+1+int(probe.below(kSeats-1)))%kSeats;
      const int a=int(probe.below(kPiecesPerSeat)),b=int(probe.below(kPiecesPerSeat));
      std::swap(layouts[seat][a],layouts[seat][b]);
    }
    if (!std::all_of(std::begin(layouts),std::end(layouts),valid_layout)) continue;
    State initial;
    init_state(initial,layouts,start.state.to_move,rules);
    Play world(initial,seed);
    world.direction=start.direction;
    if (!same_observation(observe(initial,focal),observe(start.state,focal)) ||
        !replay_generated_prefix(world,prefix,root,rules,focal)) continue;
    ++matched;
    const auto duplicate=std::any_of(worlds.begin(),worlds.end(),[&](const Play& old) {
      return std::equal(std::begin(old.state.rank_at),std::end(old.state.rank_at),std::begin(world.state.rank_at));
    });
    if (!duplicate) worlds.push_back(std::move(world));
  }
  return worlds;
}

std::pair<int,int> root_scores(const RootProbe& root,const Play& world,const Rules& rules,
                               const PublicModel& parent,int focal,DecisionKind rival) {
  auto actual=world,alternative=world;
  actual.apply(root.actual,rules);
  alternative.apply(root.alternative,rules);
  return {complete(std::move(actual),rules,parent,focal,rival),
          complete(std::move(alternative),rules,parent,focal,rival)};
}

void audit_world_preferences(const Rules& rules,const PublicModel& parent) {
  for (int family=0;family<8;++family) for (int desk=0;desk<2;++desk) {
    const int focal=family%kSeats;
    const auto rival=desk?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
    const auto start=opening(865200+family,rules);
    std::vector<PrefixStep> prefix;
    auto roots=public_roots(start,rules,parent,focal,rival,&prefix);
    std::stable_sort(roots.begin(),roots.end(),[](const RootProbe& a,const RootProbe& b) {
      return a.priority>b.priority;
    });
    expect_value(!roots.empty(),"missing generated probe root");
    size_t selected=0;
    for (size_t i=0;i<std::min<size_t>(3,roots.size());++i) {
      const auto [a,b]=root_scores(roots[i],roots[i].position,rules,parent,focal,rival);
      if (a>=0 && b>=0 && a!=b) { selected=i; break; }
    }
    const auto& root=roots[selected];
    int attempts=0,matched=0;
    const auto worlds=strict_generated_worlds(start,prefix,root,rules,focal,
                                              mix_seed(77900+family,desk),attempts,matched);
    std::cout<<"WORLD_ROOT "<<family<<' '<<focal<<' '<<desk<<' '<<root.position.state.ply<<' '
             <<root.priority<<' '<<selected<<' '<<attempts<<' '<<matched<<' '<<worlds.size()<<'\n';
    for (size_t i=0;i<worlds.size();++i) for (int reply=0;reply<2;++reply) {
      const auto [a,b]=root_scores(root,worlds[i],rules,parent,focal,
                                  reply?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic);
      std::cout<<"WORLD_PAIR "<<family<<' '<<desk<<' '<<i<<' '<<reply<<' '<<a<<' '<<b<<'\n';
    }
  }
}

struct ProbeResult { int natural=0, different=0, urgent=0, reply_plies=0; };

ProbeResult audit_probes(const std::vector<RootProbe>& roots,const std::vector<size_t>& chosen,
                         const Rules& rules,const PublicModel& parent,int focal,DecisionKind rival) {
  ProbeResult result;
  for (auto i:chosen) {
    const auto& root=roots[i];
    auto actual=root.position,alternative=root.position;
    actual.apply(root.actual,rules); alternative.apply(root.alternative,rules);
    int a_plies=0,b_plies=0;
    const int a=complete(std::move(actual),rules,parent,focal,rival,&a_plies);
    const int b=complete(std::move(alternative),rules,parent,focal,rival,&b_plies);
    result.reply_plies+=a_plies+b_plies-2*(root.position.state.ply+1);
    result.natural+=a>=0 && b>=0;
    result.different+=a>=0 && b>=0 && a!=b;
    result.urgent+=root.priority>=2;
  }
  return result;
}

void audit_root_selection(const Rules& rules,const PublicModel& parent) {
  for (int family=0;family<8;++family) for (int seat=0;seat<kSeats;++seat)
    for (int desk=0;desk<2;++desk) {
      const auto rival=desk?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
      const auto roots=public_roots(opening(865200+family,rules),rules,parent,seat,rival);
      std::vector<size_t> clock,priority;
      int last=0;
      for (size_t i=0;i<roots.size();++i) {
        const int ply=roots[i].position.state.ply;
        if (ply>last+14 && clock.size()<3) {
          clock.push_back(i);
          last=ply;
        }
        priority.push_back(i);
      }
      std::stable_sort(priority.begin(),priority.end(),[&](size_t a,size_t b) {
        return roots[a].priority>roots[b].priority;
      });
      priority.resize(clock.size());
      const auto base=audit_probes(roots,clock,rules,parent,seat,rival);
      const auto selected=audit_probes(roots,priority,rules,parent,seat,rival);
      int shared=0;
      for (auto i:clock) shared+=std::find(priority.begin(),priority.end(),i)!=priority.end();
      std::cout<<"ROOTS "<<family<<' '<<seat<<' '<<desk<<' '<<clock.size()<<' '<<shared<<' '
               <<base.natural<<' '<<selected.natural<<' '<<base.different<<' '<<selected.different<<' '
               <<base.urgent<<' '<<selected.urgent<<' '<<base.reply_plies<<' '<<selected.reply_plies<<'\n';
    }
}

#include "public_teacher_counterplay.h"
#include "public_teacher_replies.h"
#include "public_value_calibration.h"
#include "public_full_continuation.h"
#include "public_short_horizon.h"
#include "public_teacher_imitation.h"
#include "public_student_trajectory.h"
#include "public_target_ablation.h"
#include "public_early_pressure.h"
}

int main(int argc,char** argv) {
  try {
    jq::expect_value(argc==4,"expected rules, parent and child paths");
    jq::Rules rules;
    std::string error;
    jq::expect_value(jq::parse_rules(jq::read_text(argv[1]),rules,error) && !rules.marshal_reveals_flag,
                     "generation must use registered no-reveal profile");
    if (std::string(argv[3])=="--root-audit") {
      audit_root_selection(rules,load_public_model(argv[2],rules_hash(rules)));
      return 0;
    }
    if (std::string(argv[3])=="--world-audit") {
      const auto parent=load_public_model(argv[2],rules_hash(rules));
      expect_value(parent.encoding==PublicEncoding::ActionInteraction,"world audit needs JQPV0003");
      audit_world_preferences(rules,parent);
      return 0;
    }
    if (std::string(argv[3])=="--counterplay-audit") {
      const auto parent=load_public_model(argv[2],rules_hash(rules));
      expect_value(parent.encoding==PublicEncoding::ActionInteraction,"counterplay audit needs JQPV0003");
      audit_teacher_counterplay(rules,parent);
      return 0;
    }
    if (std::string(argv[3])=="--reply-audit") {
      const auto parent=load_public_model(argv[2],rules_hash(rules));
      expect_value(parent.encoding==PublicEncoding::ActionInteraction,"reply audit needs JQPV0003");
      audit_teacher_replies(rules,parent,read_text(argv[1]));
      return 0;
    }
    if (std::string(argv[3])=="--value-calibration") {
      const auto parent=load_public_model(argv[2],rules_hash(rules));
      expect_value(parent.encoding==PublicEncoding::ActionInteraction,"value calibration needs JQPV0003");
      audit_value_calibration(rules,parent);
      return 0;
    }
    if (std::string(argv[3])=="--full-continuation") {
      const auto parent=load_public_model(argv[2],rules_hash(rules));
      expect_value(parent.encoding==PublicEncoding::ActionInteraction,"continuation needs JQPV0003");
      audit_full_continuation(rules,parent,read_text(argv[1]));
      return 0;
    }
    if (std::string(argv[3])=="--short-horizon") {
      const auto parent=load_public_model(argv[2],rules_hash(rules));
      expect_value(parent.encoding==PublicEncoding::ActionInteraction,"short horizon needs JQPV0003");
      audit_short_horizon(rules,parent);
      return 0;
    }
    if (std::string(argv[3])=="--imitate-v3") {
      const auto parent=load_public_model(argv[2],rules_hash(rules));
      expect_value(parent.encoding==PublicEncoding::ActionInteraction,"imitation needs JQPV0003");
      audit_teacher_imitation(rules,parent,read_text(argv[1]));
      return 0;
    }
    if (std::string(argv[3])=="--student-trajectories") {
      const auto parent=load_public_model(argv[2],rules_hash(rules));
      audit_student_trajectories(rules,parent,read_text(argv[1]));
      return 0;
    }
    if (std::string(argv[3])=="--target-ablation") {
      const auto parent=load_public_model(argv[2],rules_hash(rules));
      audit_target_ablation(rules,parent,read_text(argv[1]));
      return 0;
    }
    if (std::string(argv[3])=="--early-pressure") {
      audit_early_pressure(rules,load_public_model(argv[2],rules_hash(rules)),read_text(argv[1]));
      return 0;
    }
    const auto parent=initialize_public_model(41019,PublicEncoding::ActionInteraction);
    jq::save_public_model(argv[2],parent,jq::rules_hash(rules));
    const auto examples=lessons(rules,parent);
    verify_limits(rules,initialize_public_model(41019));
    verify_target_contract(rules,parent);
    if (examples.empty()) { std::cout<<"UPDATES 0\n"; return 0; }
    auto child=parent;
    int updates=0;
    for (int pass=0;pass<2;++pass) for (const auto& row:examples) {
      jq::expect_value(!row.has_policy,"unwitnessed strategy label reached native generation");
      updates+=jq::update_public_model(child,row,0.004f,jq::PublicFit::ValueHead);
    }
    jq::save_public_model(argv[3],child,jq::rules_hash(rules));
    const auto restored=jq::load_public_model(argv[3],jq::rules_hash(rules));
    jq::expect_value(restored.weights==child.weights && restored.weights!=parent.weights,"generation weight replay failed");
    const auto shape=jq::public_head_shape(parent.encoding);
    jq::expect_value(std::equal(parent.weights.begin(),parent.weights.begin()+shape.value,restored.weights.begin()),
                     "reloaded training changed the frozen policy or representation");
    std::cout<<"POLICY_UPDATES 0\n";
    std::cout<<"UPDATES "<<updates<<'\n';
    compare(rules,parent,restored);
    return 0;
  } catch (const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
  }
}
