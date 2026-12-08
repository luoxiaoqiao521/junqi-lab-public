struct TeacherReplay {
  Play initial, root;
  std::vector<Move> moves;
  DecisionKind rival;
};

TeacherReplay replay_teacher_probe(const Rules& rules,const PublicModel& parent,int family,int desk,int ply,int focal) {
  expect_value(family>=0 && family<16 && desk>=0 && desk<2 && ply>=0 && ply<750,"invalid teacher probe");
  const auto first=opening(881300+family,rules);
  TeacherReplay replay{first,first,{},desk?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic};
  while (replay.root.state.ply<ply) {
    expect_value(replay.root.state.result==Result::Ongoing,"teacher prefix ended before root");
    const auto action=move_for(replay.root,rules,parent,focal,replay.rival);
    replay.moves.push_back(action);
    replay.root.apply(action,rules);
  }
  expect_value(replay.root.state.to_move==focal,"teacher prefix reached another seat");
  return replay;
}

void write_teacher_turn(const State& state,const std::vector<ArenaPublicEvent>& history,size_t cursor,int episode) {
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

Move request_teacher_reply(const TeacherReplay& replay,Move first,State expected,int episode,
                           const Rules& rules,const std::string& rule_text) {
  const int actor=expected.to_move;
  arena_referee_init(replay.initial.state,rules,episode,rule_text,"1111");
  auto state=replay.initial.state;
  std::vector<ArenaPublicEvent> history;
  size_t cursor=0;
  for (const auto move:replay.moves) {
    if (state.to_move==actor) {
      write_teacher_turn(state,history,cursor,episode);
      cursor=history.size();
    }
    const auto step_info=step(state,move,rules);
    history.push_back(arena_public_event(state.ply,step_info));
  }
  const auto step_info=step(state,first,rules);
  history.push_back(arena_public_event(state.ply,step_info));
  expect_value(state_hash(expected)==state_hash(state),"regenerated reply card differs from referee branch");
  write_teacher_turn(state,history,cursor,episode);
  std::cout<<"{\"type\":\"choose\",\"actor\":"<<actor<<",\"ply\":"<<state.ply<<'}'<<std::endl;
  const auto move=arena_move(arena_read().at("move"));
  expect_value(is_legal(state,move),"frozen challenger returned an illegal reply");
  return move;
}

void collect_teacher_reply(TeacherReplay replay,Move action,int focal,int episode,
                           const Rules& rules,const PublicModel& parent,const std::string& rule_text) {
  const auto view=observe(replay.root.state,focal);
  replay.root.apply(action,rules);
  const auto exact=exact_flag_captures(replay.root.state,view,rules);
  const int actor=replay.root.state.to_move;
  const bool active=replay.root.state.result==Result::Ongoing && view.team(actor)!=view.team(focal);
  std::cout<<"{\"type\":\"teacher_probe\",\"episode\":"<<episode<<",\"active\":"<<(active?1:0)<<'}'<<std::endl;
  int legacy_score=0,expert_score=0,legacy_took=0,expert_took=0,known=0,changed=0;
  int reply_from=-1,reply_to=-1;
  if (active) {
    const auto actor_view=observe(replay.root.state,actor);
    for (const auto move:exact) known+=actor_view.rank_at(move.to)==Flag;
    const auto expert=request_teacher_reply(replay,action,replay.root.state,episode,rules,rule_text);
    const auto legacy=move_for(replay.root,rules,parent,focal,replay.rival);
    auto branch=replay.root; // Match continuation RNG cursors after the legacy nomination.
    replay.root.apply(legacy,rules);
    branch.apply(expert,rules);
    legacy_score=complete(std::move(replay.root),rules,parent,focal,replay.rival);
    expert_score=complete(std::move(branch),rules,parent,focal,replay.rival);
    legacy_took=std::find(exact.begin(),exact.end(),legacy)!=exact.end();
    expert_took=std::find(exact.begin(),exact.end(),expert)!=exact.end();
    changed=!(expert==legacy);
    reply_from=expert.from; reply_to=expert.to;
  } else {
    expert_score=legacy_score=complete(std::move(replay.root),rules,parent,focal,replay.rival);
  }
  std::cout<<"{\"type\":\"teacher_result\",\"episode\":"<<episode<<",\"exact\":"<<exact.size()
           <<",\"known\":"<<known<<",\"legacy_took\":"<<legacy_took<<",\"expert_took\":"<<expert_took
           <<",\"legacy_score\":"<<legacy_score<<",\"expert_score\":"<<expert_score
           <<",\"expert_move\":["<<reply_from<<','<<reply_to<<"],\"changed\":"<<changed<<'}'<<std::endl;
}

void audit_teacher_replies(const Rules& rules,const PublicModel& parent,const std::string& rule_text) {
  const auto request=arena_read();
  const auto roots=request.at("roots").array;
  expect_value(!roots.empty() && roots.size()<=12,"teacher reply audit root cap exceeded");
  int episode=0;
  for (const auto& root:roots) {
    const int seat=root.at("seat").integer(), family=root.at("family").integer();
    expect_value(seat>=0 && seat<kSeats && family%kSeats==seat,"invalid teacher reply seat");
    auto replay=replay_teacher_probe(rules,parent,family,root.at("desk").integer(),root.at("ply").integer(),seat);
    const auto previous=arena_move(root.at("previous")), candidate=arena_move(root.at("candidate"));
    auto copy=replay.root;
    expect_value(peer(copy,rules,DecisionKind::TerminalHeuristic)==previous,"old candidate replay mismatch");
    for (const auto action:{previous,candidate})
      collect_teacher_reply(replay,action,seat,++episode,rules,parent,rule_text);
  }
  std::cout<<"{\"type\":\"teacher_done\"}"<<std::endl;
}
