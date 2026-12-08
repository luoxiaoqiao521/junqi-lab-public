#pragma warning(push)
#pragma warning(disable:4715)
#define main legacy_counterplay_main
#include "deadline_opening.cpp"
#undef main
#pragma warning(pop)

#include <deque>

namespace {
struct GuardChoice {
  Move action;
  int safe_count=0;
};

GuardChoice guard_within_list(const SeatDecision& d,const OpeningMarks& marks,Move base,
                              const std::vector<Move>& list,const StudentNetwork& model,const Rules& rules) {
  const auto& view=d.observation;
  if (public_terminal_flag(view,base,rules,occupied_enemies(view)) ||
      public_flag_reply(view,marks,base,rules)!=FlagReply::Risk) return {base};
  std::vector<Move> safe;
  for (auto move:list)
    if (public_flag_reply(view,marks,move,rules)==FlagReply::Clear) safe.push_back(move);
  if (safe.empty()) return {base};
  return {student_pick(d,marks,safe.front(),safe,model,rules,false),int(safe.size())};
}

struct PriorDefense {
  int ply,actor,base,guard,listed,outside;
  bool threatened;
};

struct DefenseCheckpoint {
  State state;
  PriorDefense mark;
};

PriorDefense defense_meter(const State& state,const SeatDecision& d,Move base,Move candidate,
                           const std::vector<Move>& list,const Rules& rules) {
  PriorDefense row{state.ply+1,state.to_move,early_action_key(base),early_action_key(candidate),0,0,
                   referee_flag_reply(state,base,rules)==RefereeFlagReply::Threat};
  if (!row.threatened) return row;
  for (auto action:d.actions) {
    const auto exact=referee_flag_reply(state,action,rules);
    if (exact!=RefereeFlagReply::Clear && exact!=RefereeFlagReply::Win) continue;
    if (std::find(list.begin(),list.end(),action)!=list.end()) ++row.listed;
    else ++row.outside;
  }
  return row;
}

bool piece_can_take_flag(const State& state,int id,int square,const Rules& rules) {
  if (state.result!=Result::Ongoing || !state.alive[id] || state.rank_at[square]!=Flag) return false;
  const int from=state.node_of[id],actor=state.seat_at[from];
  const auto view=observe(state,actor);
  std::vector<Move> legal;
  gen_piece_moves(view,actor,from,legal);
  return std::any_of(legal.begin(),legal.end(),[&](Move m) {
    return m.to==square && resolve(view.rank_at(from),Flag,rules)!=Outcome::DefenderWins;
  });
}

struct FirstLoss {
  struct Establish { int ply,source,target; };
  std::array<std::array<Establish,kNodes>,kPieces> ingress{};
  std::deque<DefenseCheckpoint> decisions;
  std::vector<Move> played;
  int lost=0;

  void watch(const State& state,const PriorDefense& d) {
    while (!decisions.empty() && d.ply-decisions.front().mark.ply>=10) decisions.pop_front();
    decisions.push_back({state,d});
  }

  std::array<int,4> quiet_bridge(const DefenseCheckpoint& point,int ingress_ply,int flag,const Rules& rules) const {
    std::array<int,4> total{};
    std::vector<Move> actions;
    legal_moves(point.state,actions);
    for (const auto action:actions) {
      if (point.state.seat_at[action.to]>=0 || early_action_key(action)==point.mark.base) continue;
      ++total[0];
      auto branch=point.state;
      step(branch,action,rules);
      for (int ply=point.mark.ply+1;ply<=lost && branch.result==Result::Ongoing; ++ply) {
        const auto move=played[ply-1];
        if (!is_legal(branch,move)) {
          ++total[ply==ingress_ply?1:2];
          break;
        }
        step(branch,move,rules);
      }
      total[3]+=branch.ply==lost && branch.rank_at[flag]!=Flag;
    }
    return total;
  }

  void play(const State& before,const State& after,const StepInfo& e,bool own,const Rules& rules) {
    const auto a=e.move;
    const int id=before.id_at[a.from];
    played.push_back(a);
    if (!own && !lost && before.rank_at[a.to]==Flag && e.outcome!=Outcome::DefenderWins) {
      lost=after.ply;
      const auto& formed=ingress[id][a.to];
      std::cout<<"L "<<lost<<' '<<int(e.seat)<<' '<<int(before.seat_at[a.to])<<' '
               <<formed.ply<<' '<<formed.source<<' '<<formed.target<<' '<<early_action_key(a)<<'\n';
      for (const auto& point:decisions) if (lost-point.mark.ply<=8) {
        const auto& d=point.mark;
        const bool earlier=formed.ply>0 && d.ply<formed.ply;
        std::cout<<"E "<<d.ply<<' '<<d.actor<<' '<<d.base<<' '<<d.guard<<' '<<d.threatened<<' '
                 <<d.listed<<' '<<d.outside<<' '<<earlier;
        const auto bridge=earlier?quiet_bridge(point,formed.ply,a.to,rules):std::array<int,4>{};
        for (int n:bridge) std::cout<<' '<<n;
        std::cout<<'\n';
      }
      return;
    }
    if (own || lost || !after.alive[id]) return;
    for (int square=0;square<kNodes;++square) {
      if (after.rank_at[square]!=Flag || team_of(after.seat_at[square])==team_of(e.seat)) continue;
      const bool current=piece_can_take_flag(after,id,square,rules);
      if (!current) {
        ingress[id][square]={};
      } else if (!piece_can_take_flag(before,id,square,rules)) {
        ingress[id][square]={after.ply,int(a.from),int(a.to)};
      }
    }
  }
};

void run_counterplay(uint64_t seed,int learner,int desk,const Rules& rules,const StudentNetwork& model,int arm) {
  const auto start=opening(seed,rules);
  EarlyPrefix game(start,seed);
  auto streams=review_streams(mix_seed(seed,70719));
  FirstLoss loss;
  int changed=0,first=0,actor_first=-1,original=-1,replacement=-1,true_risk=0,offered=0;
  std::cout<<"B "<<seed<<' '<<learner<<' '<<desk<<' '<<arm<<' '<<state_hash(start)<<' '<<int(start.to_move)<<'\n';
  while (game.state.result==Result::Ongoing && game.state.ply<720) {
    const auto d=seat_decision(game.state);
    const auto actor=d.observation.viewer;
    const bool own=team_of(actor)==team_of(learner);
    const auto policy=!own && desk==0?OrdinaryDarkPolicy::Route:OrdinaryDarkPolicy::Tactical;
    auto action=ordinary_dark_move(game,d,rules,policy,streams[actor]);
    if (own) {
      const auto marks=game.reply_history.for_actor(d.observation,game.marks[actor]);
      const auto list=budget_candidates(d,action,rules,4);
      action=student_pick(d,marks,action,list,model,rules,false);
      const auto pick=guard_within_list(d,marks,action,list,model,rules);
      offered+=pick.safe_count>0;
      if (!loss.lost && arm==0) loss.watch(game.state,defense_meter(game.state,d,action,pick.action,list,rules));
      if (arm==1 && !changed && !(pick.action==action)) {
        first=game.state.ply+1;
        actor_first=actor;
        original=early_action_key(action);
        replacement=early_action_key(pick.action);
        true_risk=referee_flag_reply(game.state,action,rules)==RefereeFlagReply::Threat;
        single_case_check(!actual_flag_reply(game.state,pick.action,rules),"public guard leaves immediate flag capture");
        changed=1;
        action=pick.action;
      }
    } else if (const auto win=public_flag_finish(d,action,rules)) {
      action=*win;
    }
    const auto before=game.state;
    StepInfo event;
    game.play(action,learner,rules,&event);
    if (arm==0 && !loss.lost) loss.play(before,game.state,event,own,rules);
  }
  std::cout<<"G "<<game.trace<<' '<<review_outcome(game.state.result,learner)<<' '<<game.state.ply<<' '
           <<changed<<' '<<first<<' '<<actor_first<<' '<<original<<' '<<replacement<<' '<<true_risk<<' '<<offered<<'\n';
}

Move adaptive_action(const EarlyPrefix& game,const Rules& rules,const StudentNetwork& model,
                     std::array<Rng,kSeats>& streams,int learner,OrdinaryDarkPolicy enemy) {
  const auto d=seat_decision(game.state);
  const int actor=d.observation.viewer;
  const bool own=team_of(actor)==team_of(learner);
  const auto base=ordinary_dark_move(game,d,rules,own?OrdinaryDarkPolicy::Tactical:enemy,streams[actor]);
  if (!own) return public_flag_finish(d,base,rules).value_or(base);
  const auto marks=game.reply_history.for_actor(d.observation,game.marks[actor]);
  return student_pick(d,marks,base,budget_candidates(d,base,rules,4),model,rules,false);
}

int fixed_ingress(State state,Move action,const std::vector<Move>& played,int ingress,int lost,const Rules& rules) {
  step(state,action,rules);
  while (state.ply<lost && state.result==Result::Ongoing) {
    const auto next=played[state.ply];
    if (!is_legal(state,next)) return state.ply+1==ingress?1:2;
    step(state,next,rules);
  }
  return 0;
}

int adaptive_loss(EarlyPrefix branch,std::array<Rng,kSeats> streams,Move action,int flag,int horizon,
                  int learner,const Rules& rules,const StudentNetwork& model,OrdinaryDarkPolicy enemy) {
  branch.play(action,learner,rules);
  while (branch.state.rank_at[flag]==Flag && branch.state.result==Result::Ongoing && branch.state.ply<horizon) {
    const auto reply=adaptive_action(branch,rules,model,streams,learner,enemy);
    single_case_check(is_legal(branch.state,reply),"adaptive policy chose an illegal move");
    branch.play(reply,learner,rules);
  }
  return branch.state.rank_at[flag]==Flag ? 0 : branch.state.ply;
}

void inspect_early_root(uint64_t seed,int learner,int root,int ingress,int lost,int flag,int base_key,
                        const Rules& rules,const StudentNetwork& model) {
  EarlyPrefix game(opening(seed,rules),seed);
  auto streams=review_streams(mix_seed(seed,70719));
  const auto tactical=OrdinaryDarkPolicy::Tactical;
  while (game.state.ply<root-1)
    game.play(adaptive_action(game,rules,model,streams,learner,tactical),learner,rules);
  const auto base=adaptive_action(game,rules,model,streams,learner,tactical);
  const auto d=seat_decision(game.state);
  single_case_check(early_action_key(base)==base_key && game.state.rank_at[flag]==Flag &&
                    team_of(d.observation.viewer)==team_of(learner),"reference changed at early root");
  auto follow=game;
  auto reference_rng=streams;
  std::vector<Move> played(lost);
  for (auto action=base;follow.state.ply<lost && follow.state.result==Result::Ongoing;) {
    played[follow.state.ply]=action;
    follow.play(action,learner,rules);
    if (follow.state.ply<lost && follow.state.result==Result::Ongoing)
      action=adaptive_action(follow,rules,model,reference_rng,learner,tactical);
  }
  single_case_check(follow.state.ply==lost && played.back().to==flag && follow.state.rank_at[flag]!=Flag,
                    "reference did not reproduce the recorded flag loss");
  const auto marks=game.reply_history.for_actor(d.observation,game.marks[d.observation.viewer]);
  for (auto move:d.actions) {
    if (!(move==base) && d.observation.seat_at(move.to)!=kNone) continue;
    const auto fixed=fixed_ingress(game.state,move,played,ingress,lost,rules);
    const auto same=adaptive_loss(game,streams,move,flag,lost+4,learner,rules,model,tactical);
    const auto changed=adaptive_loss(game,streams,move,flag,lost+4,learner,rules,model,OrdinaryDarkPolicy::Route);
    const auto public_reply=public_flag_reply(d.observation,marks,move,rules);
    std::cout<<"EARLY "<<root<<' '<<int(d.observation.viewer)<<' '<<early_action_key(move)<<' '
             <<(move==base)<<' '<<fixed<<' '<<same<<' '<<changed<<' '<<int(public_reply)<<'\n';
  }
}
}

int main(int argc,char** argv) {
  try {
    single_case_check(argc==3,"expected rules and specimen mode");
    Rules rules;
    std::string error;
    single_case_check(parse_rules(read_text(argv[1]),rules,error),"invalid frozen rules");
    const std::string mode=argv[2];
    if (mode=="controls") {
      flag_reply_controls(rules);
      return 0;
    }
    single_case_check(mode=="historical" || mode=="compare" || mode=="early","unsupported run mode");
    StudentNetwork model;
    single_case_check(model.load(std::cin,true),"invalid frozen student");
    uint64_t seed;
    int learner,desk,count=0;
    if (mode=="early") {
      int root,ingress,lost,flag,base;
      while (std::cin>>seed>>learner>>root>>ingress>>lost>>flag>>base) {
        single_case_check(learner>=0 && learner<4 && root>1 && root<ingress && ingress<lost &&
                          lost<=180 && flag>=0 && flag<kNodes && ++count<=4,"invalid early replay input");
        inspect_early_root(seed,learner,root,ingress,lost,flag,base,rules,model);
      }
      single_case_check(std::cin.eof() && count>0,"missing early replay input");
      return 0;
    }
    if (mode=="historical") rules.marshal_reveals_flag=true;
    std::cout<<"RULES "<<rules_hash(rules)<<' '<<rules.marshal_reveals_flag<<'\n';
    while (std::cin>>seed>>learner>>desk) {
      single_case_check(learner>=0 && learner<4 && desk>=0 && desk<2 && ++count<=64,
                        "invalid frozen assignment");
      run_counterplay(seed,learner,desk,rules,model,0);
      if (mode=="compare") run_counterplay(seed,learner,desk,rules,model,1);
    }
    single_case_check(std::cin.eof() && count>0,"empty or malformed seed grid");
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
