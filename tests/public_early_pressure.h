constexpr int early_families=16,early_game_cap=216,early_lookback=32;

bool public_rear_pressure(const Observation& view) {
  const auto& board=Board::get();
  std::array<int,kNodes> depth{};
  depth.fill(-1);
  std::vector<int> frontier;
  for (int node=0;node<kNodes;++node) if (view.seat_at(node)==view.viewer && view.rank_at(node)==Flag) {
    frontier.push_back(node);
    depth[node]=0;
  }
  // The pressure landmark is observable geometric proximity, not a claim of reachability.
  for (size_t i=0;i<frontier.size();++i) {
    const auto node=frontier[i];
    const int owner=view.seat_at(node);
    if (owner>=0 && view.team(owner)!=view.team(view.viewer)) return true;
    if (depth[node]==3) continue;
    for (auto adj:board.road(node)) if (depth[adj]<0) {
      depth[adj]=depth[node]+1;
      frontier.push_back(adj);
    }
  }
  return false;
}

bool next_capture(Play const& game,Move move,const Observation& view,const Rules& rules) {
  auto trial=game.state;
  step(trial,move,rules);
  return !exact_flag_captures(trial,view,rules).empty();
}

struct EarlyPath {
  Play opening;
  std::vector<PrefixStep> prefix;
  std::vector<RootProbe> candidates;
  int first_pressure=-1, first_exposure=-1, crisis=-1, flag_lost=-1;
};

bool take_early_sample(EarlyPath& path,const Play& game,Move actual,Move alternate,const Rules& rules,
                       const PublicModel& student) {
  const int focal=game.state.to_move;
  const auto view=observe(game.state,focal);
  const bool pressure=public_rear_pressure(view);
  const int ply=game.state.ply;
  if (pressure && path.first_pressure<0) path.first_pressure=ply;
  if (pressure && !(actual==alternate)) path.candidates.push_back({game,actual,alternate,0});
  if (!next_capture(game,actual,view,rules)) return false;
  if (path.first_exposure<0) path.first_exposure=ply;
  const auto input=game.decision(student.encoding);
  const auto marks=counterplay_marks(view,game.histories[focal].history());
  if (scan_counterplay(game,view,marks,input,rules).exact_safe) return false;
  path.crisis=ply;
  return true;
}

EarlyPath early_path(int family,int arm,const Rules& rules,const PublicModel& student,const std::string& rule_text) {
  const int focal=family%kSeats,episode=family*2+arm+1;
  const auto rival=(family/4)%2?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
  auto game=opening(909800+family,rules);
  EarlyPath path{game,{},{}};
  TeacherStream stream{{},{},episode,1u<<focal};
  std::cout<<"{\"type\":\"continuation_start\",\"focal\":"<<focal<<",\"episode\":"<<episode
           <<",\"root_ply\":0,\"recipients\":"<<(1u<<focal)<<",\"forced_first\":0}"<<std::endl;
  arena_referee_init(game.state,rules,episode,rule_text,"1111");
  int queries=0;
  const auto initial_view=observe(game.state,focal);
  while (game.state.result==Result::Ongoing && game.state.ply<early_game_cap) {
    auto actual=move_for(game,rules,student,focal,rival);
    if (game.state.to_move==focal) {
      auto expert=stream.request(game.state);
      ++queries;
      if (arm) std::swap(actual,expert);
      if (take_early_sample(path,game,actual,expert,rules,student)) break;
    }
    const auto event=game.apply(actual,rules);
    stream.events.push_back(arena_public_event(game.state.ply,event));
    path.prefix.push_back({event,observe(game.state,focal)});
    if (!retains_own_flag(game.state,initial_view)) {
      path.flag_lost=game.state.ply;
      break;
    }
  }
  std::cout<<"{\"type\":\"continuation_end\",\"episode\":"<<episode<<",\"score\":-1,\"baseline\":-1,\"plies\":"
           <<game.state.ply<<",\"external_turns\":"<<queries<<",\"focal_teacher_turns\":"<<queries
           <<",\"focal_teacher_agreement\":0,\"first_pressure\":"<<path.first_pressure
           <<",\"first_exposure\":"<<path.first_exposure<<",\"crisis\":"<<path.crisis
           <<",\"flag_lost\":"<<path.flag_lost<<'}'<<std::endl;
  return path;
}

struct EarlyBranch {
  int exposed=-1,flag_lost=-1,points=-1,reply_ply=-1,reply_seat=-1,reply_from=-1,reply_to=-1,exit_reason=0;
};

EarlyBranch play_early_branch(Play game,Move first,int horizon,const Rules& rules,
                              const PublicModel& student,int focal,DecisionKind rival) {
  EarlyBranch evidence;
  const int root=game.state.ply;
  const auto initial_view=observe(game.state,focal);
  while (game.state.result==Result::Ongoing && game.state.ply<=horizon) {
    const int ply=game.state.ply,actor=game.state.to_move;
    const auto actual=ply==root?first:move_for(game,rules,student,focal,rival);
    if (evidence.reply_ply<0 && (actor&1)!=(focal&1)) {
      evidence.reply_ply=ply; evidence.reply_seat=actor;
      evidence.reply_from=actual.from; evidence.reply_to=actual.to;
    }
    if (actor==focal && evidence.exposed<0 && next_capture(game,actual,observe(game.state,focal),rules))
      evidence.exposed=ply;
    const auto event=game.apply(actual,rules);
    if (evidence.flag_lost<0 && !retains_own_flag(game.state,initial_view)) {
      evidence.flag_lost=game.state.ply;
      evidence.exit_reason=int(event.exit_reason[focal]);
    }
  }
  evidence.points=bounded_legacy(std::move(game),rules,student,focal,rival);
  return evidence;
}

void write_early_branch(std::ostream& out,const EarlyBranch& x) {
  out<<'['<<x.exposed<<','<<x.flag_lost<<','<<x.points<<','<<x.reply_ply<<','<<x.reply_seat<<','
     <<x.reply_from<<','<<x.reply_to<<','<<x.exit_reason<<']';
}

void evaluate_early_path(std::ostream& out,const EarlyPath& path,const Rules& rules,
                         const PublicModel& student,int family) {
  if (path.crisis<0) return;
  const int focal=family%kSeats;
  for (const auto& root:path.candidates) {
    const int ply=root.position.state.ply;
    if (ply>=path.crisis || path.crisis-ply>early_lookback) continue;
    int attempts=0,matched=0;
    const auto worlds=strict_generated_worlds(path.opening,path.prefix,root,rules,focal,
                                               mix_seed(910200+family,uint64_t(ply)),attempts,matched);
    const auto base=root.position.decision(student.encoding);
    out<<"{\"type\":\"early_root\",\"family\":"<<family<<",\"ply\":"<<ply<<",\"crisis\":"<<path.crisis
       <<",\"worlds\":"<<worlds.size()<<",\"attempts\":"<<attempts<<",\"matched\":"<<matched
       <<",\"moves\":[["<<int(root.actual.from)<<','<<int(root.actual.to)<<"],["
       <<int(root.alternative.from)<<','<<int(root.alternative.to)<<"]],\"pairs\":[";
    for (size_t i=0;i<worlds.size();++i) {
      const auto info=worlds[i].decision(student.encoding);
      expect_value(base.board==info.board && base.legal==info.legal && base.action==info.action,
                   "early counterplay changed the released observation or legal table");
      for (int desk=0;desk<2;++desk) {
        const auto rival=desk?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
        const auto horizon=std::min(path.crisis+4,early_game_cap);
        if (i || desk) out<<',';
        out<<"{\"world\":"<<i<<",\"desk\":"<<desk<<",\"old\":";
        write_early_branch(out,play_early_branch(worlds[i],root.actual,horizon,rules,student,focal,rival));
        out<<",\"alternate\":";
        write_early_branch(out,play_early_branch(worlds[i],root.alternative,horizon,rules,student,focal,rival));
        out<<'}';
      }
    }
    out<<"]}\n";
  }
}

void audit_early_pressure(const Rules& rules,const PublicModel& student,const std::string& rule_text) {
  expect_value(student.encoding==PublicEncoding::TargetContext,"R799 needs frozen matched JQPV0004");
  std::ostringstream evidence;
  for (int family=0;family<early_families;++family) {
    const auto trace=early_path(family,0,rules,student,rule_text);
    evaluate_early_path(evidence,trace,rules,student,family);
    early_path(family,1,rules,student,rule_text);
  }
  std::cout<<evidence.str()<<"{\"type\":\"early_done\"}"<<std::endl;
}
