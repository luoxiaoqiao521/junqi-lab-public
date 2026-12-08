#include <chrono>
#include "../sim/replay.h"
#include "../sim/public_policy_value_input.h"
#include "../sim/arena_protocol.h"
#include "m1_sample_io.h"
#include "m2_belief_head.h"
#include "m2_value_summary.h"
#include "../sim/public_reply_history.h"
#include "../sim/replay_deadline.h"

namespace {
using namespace m1;
constexpr int cap=360;

struct Game {
  State state;
  std::array<PublicPrefix,kSeats> history;
  explicit Game(const State& start):state(start),history{
    PublicPrefix(observe(start,0)),PublicPrefix(observe(start,1)),
    PublicPrefix(observe(start,2)),PublicPrefix(observe(start,3))} {}

  PublicDecision input(const Rules& rules,int seat) const {
    return encode_public_decision(observe(state,seat),history[seat].history(),rules.ccw,
                                  PublicEncoding::TargetContext);
  }

  ArenaPublicEvent apply(Move move,const Rules& rules,StepInfo* detail=nullptr) {
    const auto before=state;
    expect_value(is_legal(state,move),"illegal M1 choice");
    const auto event=step(state,move,rules);
    if (detail) *detail=event;
    for (int seat=0;seat<kSeats;++seat)
      history[seat].advance(observe(before,seat),observe(state,seat),move,event.outcome,
                            event.skipped_mask,event.eliminated_mask,rules);
    return arena_public_event(state.ply,event);
  }
};

void emit_turn(const State& state,const std::vector<ArenaPublicEvent>& history,size_t cursor,int episode) {
  auto turn=parse_json(arena_development_turn(seat_decision(state),{},episode));
  std::ostringstream events;
  events<<'[';
  for (size_t i=cursor;i<history.size();++i) {
    if (i>cursor) events<<',';
    arena_event_json(events,history[i]);
  }
  events<<']';
  turn.object["events"]=parse_json(events.str());
  turn.object["type"]=parse_json("\"turn\"");
  std::cout<<dump_json(turn)<<std::endl;
}

State state_from(const std::string& path,int first_actor,const Rules& rules) {
  std::ifstream in(path);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  for (auto& layout:layouts) {
    for (auto& rank:layout) {
      int value=-1;
      expect_value(bool(in>>value) && value>=Flag && value<RankCount,"invalid M1 opening rank");
      rank=int8_t(value);
    }
    expect_value(valid_layout(layout),"invalid M1 opening");
  }
  expect_value((in>>std::ws).eof(),"unexpected M1 opening tail");
  State state;
  init_state(state,layouts,first_actor,rules);
  return state;
}

int points(Result result,int seat) {
  if (result==Result::Draw) return 1;
  if (result==Result::Truncated || result==Result::Ongoing) return -1;
  return int(result)==1+team_of(seat)?2:0;
}

Tower load_policy(const std::string& path,uint64_t rules);
using BeliefSeats=std::array<std::vector<m2belief::Datum>,kSeats>;
void write_labels(const BeliefSeats& seats,const std::string& path);

void collect_belief_rows(const Game& game,int actor,BeliefSeats& samples) {
  const auto view=observe(game.state,actor);
  const auto& history=game.history[actor].history();
  for (int node=0;node<kNodes;++node) {
    if (view.seat_at(node)<0 || view.rank_at(node)!=Unknown) continue;
    auto row=m2belief::encode(view,history,node);
    // The referee appends the label after creating the policy-visible input.
    row.truth=game.state.rank_at[node];
    expect_value(row.truth>=Flag && row.truth<RankCount && (row.allowed&(1u<<row.truth)),
                 "belief truth outside the observed rank domain");
    samples[actor].push_back(row);
  }
}

void set_reveal_feature(PublicDecision& input,const Rules& rules) {
  constexpr int rule_slot=kNodes*pv_node_width+7;
  expect_value(input.board[rule_slot]==0.f,"acting-seat rule channel occupied");
  input.board[rule_slot]=float(rules.marshal_reveals_flag);
}

uint64_t dual_policy_profile(const Rules& dark,const Rules& reveal) {
  expect_value(!dark.marshal_reveals_flag && reveal.marshal_reveals_flag,"wrong pair of policy profiles");
  auto expect_reveal=dark;
  expect_reveal.marshal_reveals_flag=true;
  expect_value(rules_hash(expect_reveal)==rules_hash(reveal),"dual profiles differ outside flag reveal");
  return mix_seed(rules_hash(dark),rules_hash(reveal));
}

struct Table {
  Game game;
  Windows samples;
  std::array<unsigned,kSeats*phases> seen{};
  std::array<size_t,kSeats> cursor{};
  std::vector<ArenaPublicEvent> events;
  int episode, focal, external_turns=0;
  unsigned recipients;
  Move first_focal{};
  bool focal_moved=false;
  bool mixed_teachers=false, reveal_feature=false, terminal_partner=false;
  std::array<Rng,kSeats> peer_rng;
  std::mt19937 sampling;

  Table(const State& start,int id,int seat,bool collect,uint64_t seed,bool swap_partner):
    game(start),episode(id),focal(seat),recipients(collect?15u:(1u<<(seat^1))|(swap_partner?0u:(1u<<(seat^2)))),
    peer_rng{Rng(mix_seed(seed,0)),Rng(mix_seed(seed,1)),Rng(mix_seed(seed,2)),Rng(mix_seed(seed,3))},
    sampling(uint32_t(mix_seed(seed,4))) {}

  Move external(int actor) {
    emit_turn(game.state,events,cursor[actor],episode);
    cursor[actor]=events.size();
    const auto response=arena_read();
    expect_value(response.at("episode").integer()==episode && response.at("ply").integer()==game.state.ply,
                 "M1 reply cursor mismatch");
    ++external_turns;
    return arena_move(response.at("move"));
  }

  void record(const Rules& rules,int actor,Move move) {
    const int bin=actor*phases+game.state.ply/(cap/phases);
    auto& window=samples[bin];
    const auto index=std::uniform_int_distribution<unsigned>(0,seen[bin]++)(sampling);
    if (index>=frames) return;
    auto input=game.input(rules,actor);
    if (reveal_feature) set_reveal_feature(input,rules);
    const auto target=std::find(input.legal.begin(),input.legal.end(),move);
    expect_value(target!=input.legal.end(),"M1 teacher action not in public legal list");
    Sample row{nonzero(input.board),std::move(input.action),unsigned(target-input.legal.begin())};
    if (window.size()<frames) window.push_back(std::move(row));
    else window[index]=std::move(row);
  }

  Move native(const Rules& rules,int actor,const PublicModel* baseline,const Tower& policy) {
    if (actor!=focal) {
      const auto view=observe(game.state,actor);
      Move move{};
      const bool route=mixed_teachers || (actor==(focal^2) && !terminal_partner);
      const auto kind=route?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
      expect_value(DecisionScorer(view,rules,kind).choose(peer_rng[actor],move),
                   "missing terminal heuristic move");
      return move;
    }
    auto input=game.input(rules,actor);
    if (reveal_feature) set_reveal_feature(input,rules);
    const auto distribution=baseline?predict_public(*baseline,input).policy:policy_prediction(policy,input);
    const auto index=std::max_element(distribution.begin(),distribution.end())-distribution.begin();
    if (!focal_moved) first_focal=input.legal[index];
    focal_moved=true;
    return input.legal[index];
  }
};

void game_run(int argc,char** args,const Rules& rules,const std::string& rule_text) {
  const std::string mode=args[1];
  const int episode=std::stoi(args[4]), first_actor=std::stoi(args[5]), focal=std::stoi(args[6]);
  expect_value(episode>0 && first_actor>=0 && first_actor<kSeats && focal>=0 && focal<kSeats,
               "invalid M1 game arguments");
  const bool belief=mode=="collect-belief", dual=mode=="dual";
  const bool collect=belief || mode=="collect" || mode=="dual-collect" || mode=="mix-collect";
  const bool alternate=argc>=11;
  const auto partner=alternate?std::string(args[10]):"v3";
  const bool swap_partner=partner=="route-partner" || partner=="terminal-partner";
  Table table(state_from(args[3],first_actor,rules),episode,focal,collect,std::stoull(args[7]),swap_partner);
  table.mixed_teachers=mode=="mix-collect";
  table.terminal_partner=partner=="terminal-partner";
  table.reveal_feature=dual || mode=="dual-collect" || table.mixed_teachers;
  if (table.mixed_teachers) table.recipients=(1u<<focal)|(1u<<(focal^1));
  Rules model_rules=rules;
  std::string error;
  if (alternate) expect_value(parse_rules(read_text(args[9]),model_rules,error),"invalid frozen source profile");
  Model child;
  BeliefSeats labels;
  std::array<unsigned,kSeats> belief_cursors{};
  std::optional<PublicModel> baseline;
  if (mode=="old") baseline=load_public_model(args[8],rules_hash(model_rules));
  if (mode=="new") model_io(child,args[8],rules_hash(model_rules),false);
  if (mode=="ablation") child.policy=load_policy(args[8],rules_hash(model_rules));
  if (dual) {
    Rules reveal;
    expect_value(argc==12 && parse_rules(read_text(args[11]),reveal,error),"invalid dual policy reveal profile");
    const auto active=rules_hash(rules);
    expect_value(active==rules_hash(model_rules) || active==rules_hash(reveal),"wrong active dual rules");
    child.policy=load_policy(args[8],dual_policy_profile(model_rules,reveal));
  }
  std::cout<<"{\"type\":\"continuation_start\",\"episode\":"<<episode<<",\"focal\":"<<focal
           <<",\"recipients\":"<<table.recipients<<",\"root_ply\":0,\"forced_first\":0}"<<std::endl;
  arena_referee_init(table.game.state,rules,episode,rule_text,"1111");
  while (table.game.state.result==Result::Ongoing && table.game.state.ply<cap) {
    const int actor=table.game.state.to_move;
    const auto move=(table.recipients&(1u<<actor))?table.external(actor):
        table.native(rules,actor,baseline?&*baseline:nullptr,child.policy);
    if (belief && belief_cursors[actor]++%8==0) collect_belief_rows(table.game,actor,labels);
    if (collect && !belief && (table.recipients&(1u<<actor))) table.record(rules,actor,move);
    table.events.push_back(table.game.apply(move,rules));
  }
  if (belief) write_labels(labels,args[8]);
  else if (collect) save_samples(args[8],table.samples);
  std::cout<<"{\"type\":\"continuation_end\",\"episode\":"<<episode<<",\"score\":"
           <<points(table.game.state.result,focal)<<",\"result\":"<<int(table.game.state.result)
           <<",\"first_focal\":"<<(table.focal_moved?int(table.first_focal.from)*kNodes+table.first_focal.to:-1)
           <<",\"baseline\":-1,\"plies\":"<<table.game.state.ply
           <<",\"external_turns\":"<<table.external_turns
           <<",\"focal_teacher_turns\":0,\"focal_teacher_agreement\":0}"<<std::endl;
}

struct Trajectory {
  Windows samples;
  Result result;
  std::vector<unsigned> seat_ids(bool natural) const {
    std::vector<unsigned> out;
    if (natural && points(result,0)<0) return out;
    for (unsigned seat=0;seat<kSeats;++seat)
      for (int p=0;p<phases;++p) if (!samples[seat*phases+p].empty()) {
        out.push_back(seat);
        break;
      }
    return out;
  }
};

using Families=std::vector<std::vector<Trajectory>>;
Families read_manifest(const std::string& path) {
  std::ifstream in(path);
  Families all;
  unsigned family=0;
  int result=0;
  std::string file;
  while (in>>family>>result>>std::quoted(file)) {
    expect_value(family<=all.size() && result>=0 && result<=int(Result::Truncated),"invalid M1 manifest row");
    if (family==all.size()) all.emplace_back();
    all[family].push_back({load_samples(file),Result(result)});
  }
  expect_value(in.eof() && !all.empty(),"empty M1 manifest");
  return all;
}

template<class T> const auto& sample_from(const T& values,std::mt19937& rng) {
  return values[std::uniform_int_distribution<size_t>(0,values.size()-1)(rng)];
}

struct TrainingGame {
  const Trajectory* trajectory;
  std::vector<unsigned> seats;
};
using TrainingFamilies=std::vector<std::vector<TrainingGame>>;

TrainingFamilies usable(const Families& dataset,bool natural) {
  TrainingFamilies out;
  for (const auto& family:dataset) {
    std::vector<TrainingGame> group;
    for (const auto& game:family) {
      auto seats=game.seat_ids(natural);
      if (!seats.empty()) group.push_back({&game,std::move(seats)});
    }
    if (!group.empty()) out.push_back(std::move(group));
  }
  return out;
}

int train(Tower& tower,const Families& dataset,bool value,std::mt19937& rng,
          int fixed_updates=0,bool adam=true) {
  const auto groups=usable(dataset,value);
  expect_value(!groups.empty(),"M1 has no usable trajectories");
  int count=0;
  for (const auto& family:groups) for (const auto& game:family)
    for (const auto& window:game.trajectory->samples) count+=int(window.size());
  const int iterations=fixed_updates?fixed_updates:std::min(1024,count*8/32);
  for (int step=0;step<iterations;++step) {
    for (int i=0;i<32;++i) {
      const auto& game=sample_from(sample_from(groups,rng),rng);
      const auto seat=sample_from(game.seats,rng);
      std::vector<unsigned> reached;
      for (unsigned p=0;p<phases;++p)
        if (!game.trajectory->samples[seat*phases+p].empty()) reached.push_back(p);
      const auto& row=sample_from(game.trajectory->samples[seat*phases+sample_from(reached,rng)],rng);
      if (value) {
        const auto f=tower.forward(row.board);
        const float error=value_prediction(f)-.5f*float(points(game.trajectory->result,int(seat)));
        tower.backprop(row.board,f,&error);
      } else {
        policy_lesson(tower,row.board,row.action,row.choice);
      }
    }
    tower.update(32,adam);
  }
  return count;
}

void audit_crosses() {
  for (int rank=0;rank<RankCount;++rank) for (int i=0;i<int(crosses.size());++i) {
    Action row{};
    row[pv_source_rank+rank]=1.f;
    row[crosses[i]]=1.f;
    row[8]=float(rank==Engineer);
    const auto expanded=action_input(row);
    expect_value(std::find(expanded.begin(),expanded.end(),
      std::make_pair(pv_target_context_width+rank*int(crosses.size())+i,1.f))!=expanded.end(),
      "missing M1 registered action interaction");
    expect_value((expanded.back().first==actions-1)==(rank==Engineer && crosses[i]==pv_target_mine_possible),
                 "missing or spurious engineer/mine channel");
  }
}

void equal_decision(const Game& original,const Game& alternative,const Rules& rules,
                    const Model& model,int viewer,bool with_rule) {
  auto x=original.input(rules,viewer), y=alternative.input(rules,viewer);
  if (with_rule) { set_reveal_feature(x,rules); set_reveal_feature(y,rules); }
  const auto a=nonzero(x.board), b=nonzero(y.board);
  const auto p=policy_prediction(model.policy,x);
  const auto q=policy_prediction(model.policy,y);
  const auto v=value_prediction(model.value.forward(a)), w=value_prediction(model.value.forward(b));
  expect_value(x.legal==y.legal && x.action==y.action && a==b &&
               p.size()==q.size() && std::memcmp(p.data(),q.data(),p.size()*sizeof(float))==0 &&
               std::memcmp(&v,&w,sizeof(float))==0,"M1 output changed with hidden enemy or partner identities");
}

void shared_prefix(Game& game,Game& alternative,const Rules& rules) {
  for (int i=0;i<kSeats;++i) {
    std::vector<Move> legal;
    legal_moves(game.state,legal);
    const auto move=std::find_if(legal.begin(),legal.end(),[&](Move m) {
      return game.state.seat_at[m.to]==kNone && is_legal(alternative.state,m);
    });
    expect_value(move!=legal.end(),"M1 fixture has no shared quiet action");
    game.apply(*move,rules);
    alternative.apply(*move,rules);
    expect_value(game.state.to_move==alternative.state.to_move,"M1 changed a public actor");
  }
}

void audit_isolation(const Model& model,const Rules& rules,bool with_rule=false) {
  Rng seed(910799);
  for (int viewer=0;viewer<kSeats;++viewer) {
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    for (auto& layout:layouts) generate_layout(layout,seed);
    State start;
    init_state(start,layouts,viewer,rules);
    for (int seat:{viewer^1,viewer^2}) {
      auto& layout=layouts[seat];
      bool swapped=false;
      for (int i=0;i<kPiecesPerSeat && !swapped;++i) for (int j=i+1;j<kPiecesPerSeat && !swapped;++j) {
        if (layout[i]==layout[j] || layout[i]==Flag || layout[j]==Flag) continue;
        std::swap(layout[i],layout[j]);
        if (valid_layout(layout)) swapped=true;
        else std::swap(layout[i],layout[j]);
      }
      expect_value(swapped,"vacuous M1 hidden-rank replacement");
      State referee;
      init_state(referee,layouts,viewer,rules);
      Game original(start), alternative(referee);
      equal_decision(original,alternative,rules,model,viewer,with_rule);
      shared_prefix(original,alternative,rules);
      equal_decision(original,alternative,rules,model,viewer,with_rule);
      // Restore the original layout before testing the other side.
      for (int i=0;i<kPiecesPerSeat;++i) layout[i]=start.rank_at[layout_slot_node(seat,i)];
    }
  }
}

void train_model(const Rules& rules,const std::string& data,const std::string& output) {
  const auto dataset=read_manifest(data);
  Model model;
  std::mt19937 rng(910799);
  model.policy.init(rng);
  model.value.init(rng);
  const auto value_before=model.value;
  std::mt19937 policy_rng(910799),value_rng(910800);
  const int policy_rows=train(model.policy,dataset,false,policy_rng);
  expect_value(value_before.a.weights==model.value.a.weights && value_before.b.weights==model.value.b.weights &&
               value_before.head.weights==model.value.head.weights && model.value.updates==0,
               "M1 policy touched value state");
  const int value_rows=train(model.value,dataset,true,value_rng);
  model_io(model,output,rules_hash(rules),true);
  Model reloaded;
  model_io(reloaded,output,rules_hash(rules),false);
  for (const auto& pair:{std::make_pair(&model.policy,&reloaded.policy),std::make_pair(&model.value,&reloaded.value)})
    expect_value(pair.first->a.weights==pair.second->a.weights && pair.first->b.weights==pair.second->b.weights &&
                 pair.first->head.weights==pair.second->head.weights,"M1 model reload differs");
  audit_crosses();
  audit_isolation(reloaded,rules);
  double family_mean=0.;
  const auto groups=usable(dataset,true);
  for (const auto& family:groups) {
    double game_mean=0.;
    for (const auto& game:family) {
      double seat_mean=0.;
      for (unsigned seat:game.seats) seat_mean+=.5*points(game.trajectory->result,int(seat));
      game_mean+=seat_mean/double(game.seats.size());
    }
    family_mean+=game_mean/double(family.size());
  }
  std::cout<<"{\"policy_rows\":"<<policy_rows<<",\"value_rows\":"<<value_rows
           <<",\"policy_updates\":"<<model.policy.updates<<",\"value_updates\":"<<model.value.updates
           <<",\"fitted_mean\":"<<std::setprecision(12)<<family_mean/double(groups.size())
           <<",\"interaction_audit\":true,\"bitwise_isolation_cases\":16}"<<std::endl;
}

void calibrate(const Rules& rules,const std::string& data,const std::string& path,int result,double fitted) {
  Model model;
  model_io(model,path,rules_hash(rules),false);
  const auto frames_read=load_samples(data);
  double error=0.,constant=0.,empirical=0.;
  unsigned seats=0,rows=0,policy_correct=0;
  for (int seat=0;seat<kSeats;++seat) {
    const double target=.5*points(Result(result),seat);
    double seat_error=0.;
    unsigned reached=0;
    for (int p=0;p<phases;++p) {
      const auto& window=frames_read[seat*phases+p];
      if (window.empty()) continue;
      double window_error=0.;
      for (const auto& row:window) {
        const double delta=value_prediction(model.value.forward(row.board))-target;
        window_error+=delta*delta;
        const auto prob=probabilities(model.policy.forward(row.board),candidates(row.action));
        policy_correct+=size_t(std::max_element(prob.begin(),prob.end())-prob.begin())==row.choice;
      }
      seat_error+=window_error/double(window.size());
      ++reached;
      rows+=unsigned(window.size());
    }
    if (!reached) continue;
    error+=seat_error/reached;
    constant+=(.5-target)*(.5-target);
    empirical+=(fitted-target)*(fitted-target);
    ++seats;
  }
  expect_value(seats>0 && rows>0,"missing M1 calibration trajectories");
  std::cout<<std::setprecision(12)<<"{\"mse\":"<<error/seats<<",\"constant_mse\":"<<constant/seats
           <<",\"fitted_mse\":"<<empirical/seats
           <<",\"seats\":"<<seats<<",\"rows\":"<<rows<<",\"policy_correct\":"<<policy_correct<<'}'<<std::endl;
}

#include "m1_policy_ablation.h"
#include "m2_belief_trial.h"
#include "m2_value_search.h"
#include "m2_value_search_trial.h"
#include "wave11_boundary.h"
#include "m3_residual_table.h"
#include "m2_policy_transfer.h"
#include "w11_pilot.h"
}

int main(int argc,char** args) {
  try {
    expect_value(argc>=3,"missing M1 command");
    const std::string mode=args[1];
    const auto rule_text=read_text(args[2]);
    Rules rules;
    std::string error;
    expect_value(parse_rules(rule_text,rules,error),"invalid M1 rule configuration");
    if ((argc==9 || argc==11 || argc==12) &&
        (mode=="collect" || mode=="collect-belief" || mode=="old" || mode=="new" || mode=="ablation" ||
         mode=="dual" || mode=="dual-collect" || mode=="mix-collect"))
      game_run(argc,args,rules,rule_text);
    else if (argc==5 && mode=="train") train_model(rules,args[3],args[4]);
    else if (argc==7 && mode=="train-policy") train_policy(rules,args[3],args[4],args[5],args[6]);
    else if (argc==6 && mode=="train-dual") train_dual(rules,args[3],args[4],args[5]);
    else if (argc==6 && mode=="generate-fit") generate_fit(args[3],std::stoull(args[4]),std::stoi(args[5]));
    else if (argc==5 && mode=="train-belief") train_belief(rules,args[3],args[4]);
    else if (argc==6 && mode=="score-belief") score_belief(rules,args[3],args[4],args[5]);
    else if (argc==5 && mode=="w11-isolate") w_isolation(rules,args[3],args[4]);
    else if (argc==6 && mode=="w11-cold") w_cold(args);
    else if (argc==6 && mode=="w11-train") w_train(args);
    else if (argc==11 && mode=="w11-game") w_game(rules,args);
    else if (argc==10 && mode=="w11-probe") w_probe(rules,args);
    else if (argc==6 && mode=="wave11-boundary") wave11_boundary(rules,args);
    else if (argc==6 && mode=="audit-search") audit_search_models(rules,args[3],args[4],args[5]);
    else if (argc==12 && mode=="m2-search") search_game(args,rules,rule_text);
    else if (argc==9 && mode=="v3-residual-table") residual_table(args,rules,rule_text);
    else if (argc==3 && mode=="v3-residual-isolation") residual_isolation(rules,rule_text);
    else if (argc==4 && mode=="audit-belief") verify_belief(rules,args[3]);
    else if (argc==7 && mode=="calibrate") calibrate(rules,args[3],args[4],std::stoi(args[5]),std::stod(args[6]));
    else throw std::invalid_argument("bad M1 command shape");
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
