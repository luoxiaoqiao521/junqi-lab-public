constexpr int continuation_cap=900, continuation_families=8;

struct TeacherStream {
  std::vector<ArenaPublicEvent> events;
  std::array<size_t,kSeats> cursors{};
  int episode;
  unsigned recipients;

  bool external(int actor) const { return (recipients&(1u<<actor))!=0; }

  Move request(const State& state) {
    const int actor=state.to_move;
    write_teacher_turn(state,events,cursors[actor],episode);
    cursors[actor]=events.size();
    const auto response=arena_read();
    expect_value(response.at("episode").integer()==episode && response.at("ply").integer()==state.ply,
                 "wrong continuation episode or cursor");
    const auto move=arena_move(response.at("move"));
    expect_value(is_legal(state,move),"illegal full continuation move");
    return move;
  }

  void play(Play& game,Move move,const Rules& rules) {
    const auto event=game.apply(move,rules);
    events.push_back(arena_public_event(game.state.ply,event));
  }
};

int bounded_points(const State& state,int focal) {
  return state.result==Result::Ongoing?-1:team_points(state,focal);
}

int bounded_legacy(Play game,const Rules& rules,const PublicModel& parent,int focal,DecisionKind rival) {
  while (game.state.result==Result::Ongoing && game.state.ply<continuation_cap)
    game.apply(move_for(game,rules,parent,focal,rival),rules);
  return bounded_points(game.state,focal);
}

void run_full_continuation(const TeacherReplay& replay,int focal,int episode,const Rules& rules,
                           const PublicModel& parent,const std::string& rule_text,
                           std::optional<Move> first,std::optional<Move> expected,int baseline,
                           bool v3_partner,bool v3_focal) {
  const unsigned enemies=(1u<<(focal^1))|(1u<<(focal^3));
  const unsigned recipients=enemies|(v3_partner?(1u<<(focal^2)):0)|(v3_focal?(1u<<focal):0);
  std::cout<<"{\"type\":\"continuation_start\",\"focal\":"<<focal<<",\"episode\":"<<episode
           <<",\"root_ply\":"<<replay.root.state.ply<<",\"recipients\":"<<recipients
           <<",\"forced_first\":"<<(first?1:0)<<'}'<<std::endl;
  arena_referee_init(replay.initial.state,rules,episode,rule_text,"1111");
  TeacherStream stream{{},{},episode,recipients};
  auto prefix=replay.initial;
  for (const auto move:replay.moves) {
    if (stream.external(prefix.state.to_move)) stream.request(prefix.state);
    stream.play(prefix,move,rules);
  }
  expect_value(state_hash(prefix.state)==state_hash(replay.root.state),"full continuation prefix differs");
  auto game=replay.root;
  if (first) {
    if (stream.external(game.state.to_move)) stream.request(game.state);
    stream.play(game,*first,rules);
  }
  int external_turns=0,focal_turns=0,focal_agreement=0;
  bool first_enemy=false;
  while (game.state.result==Result::Ongoing && game.state.ply<continuation_cap) {
    auto move=move_for(game,rules,parent,focal,replay.rival);
    const int actor=game.state.to_move;
    if (stream.external(actor)) {
      const auto expert=stream.request(game.state);
      if ((actor&1)!=(focal&1) && !first_enemy) {
        if (expected) expect_value(expert==*expected,"v3 first-turn replay differs");
        first_enemy=true;
      }
      if (actor==focal) { ++focal_turns; focal_agreement+=expert==move; }
      move=expert;
      ++external_turns;
    }
    stream.play(game,move,rules);
  }
  expect_value(!expected || first_enemy,"missing frozen first reply");
  std::cout<<"{\"type\":\"continuation_end\",\"episode\":"<<episode<<",\"score\":"
           <<bounded_points(game.state,focal)<<",\"baseline\":"<<baseline<<",\"plies\":"<<game.state.ply
           <<",\"external_turns\":"<<external_turns<<",\"focal_teacher_turns\":"<<focal_turns
           <<",\"focal_teacher_agreement\":"<<focal_agreement<<'}'<<std::endl;
}

void audit_full_continuation(const Rules& rules,const PublicModel& parent,const std::string& rule_text) {
  const auto request=arena_read();
  const auto roots=request.at("roots").array;
  const bool partner=request.object.count("v3_partner") && request.at("v3_partner").boolean();
  const bool focal_v3=request.object.count("v3_focal") && request.at("v3_focal").boolean();
  expect_value(roots.size()==4,"expected the four frozen reply cases");
  int episode=0;
  for (const auto& root:roots) {
    const int seat=root.at("seat").integer(), family=root.at("family").integer();
    expect_value(seat>=0 && seat<kSeats && family%kSeats==seat,"invalid continuation seat");
    const auto replay=replay_teacher_probe(rules,parent,family,root.at("desk").integer(),root.at("ply").integer(),seat);
    const auto arms=root.at("arms").array;
    expect_value(arms.size()==2,"missing frozen arm");
    for (const auto& arm:arms)
      run_full_continuation(replay,seat,++episode,rules,parent,rule_text,arena_move(arm.at("first")),
                            arena_move(arm.at("reply")),arm.at("score").integer(),partner,focal_v3);
  }
  for (int family=0;family<continuation_families;++family) {
    const int seat=family%kSeats;
    const auto start=opening(890410+family,rules);
    const auto rival=family/4?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
    const TeacherReplay replay{start,start,{},rival};
    const int baseline=bounded_legacy(start,rules,parent,seat,rival);
    run_full_continuation(replay,seat,++episode,rules,parent,rule_text,std::nullopt,std::nullopt,baseline,partner,focal_v3);
  }
  std::cout<<"{\"type\":\"continuation_done\"}"<<std::endl;
}
