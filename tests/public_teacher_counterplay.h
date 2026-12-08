// Included inside the native generation probe. The program only constructs
// the exact flag reply as referee evidence, after public nomination.
OpeningMarks counterplay_marks(const Observation& view,const PublicHistory& history) {
  OpeningMarks marks(view,false);
  marks.moved=history.moved;
  for (int node=0;node<kNodes;++node)
    if (view.seat_at(node)>=0) marks.ranks[node]=all_evidence_ranks & ~history.excluded[node];
  return marks;
}

std::vector<Move> exact_flag_captures(const State& state,const Observation& focal,const Rules& rules) {
  std::vector<Move> actions;
  if (state.result!=Result::Ongoing || focal.team(state.to_move)==focal.team(focal.viewer)) return actions;
  legal_moves(state,actions);
  actions.erase(std::remove_if(actions.begin(),actions.end(),[&](Move a) {
    return focal.rank_at(a.to)!=Flag || state.rank_at[a.to]!=Flag ||
           resolve(state.rank_at[a.from],Flag,rules)==Outcome::DefenderWins;
  }),actions.end());
  return actions;
}

struct CounterplayScan {
  int exact_safe=0, proved_clear=0;
  std::optional<Move> public_pick;
};

CounterplayScan scan_counterplay(const Play& game,const Observation& view,const OpeningMarks& marks,
                                 const PublicDecision& input,const Rules& rules) {
  CounterplayScan result;
  DecisionScorer score(view,rules,DecisionKind::TerminalHeuristic);
  int best=std::numeric_limits<int>::min();
  for (const auto move:input.legal) {
    const auto proof=public_flag_reply(view,marks,move,rules);
    auto after=game.state;
    step(after,move,rules);
    const bool safe=exact_flag_captures(after,view,rules).empty();
    result.exact_safe+=safe;
    if (proof!=FlagReply::Clear) continue;
    expect_value(safe,"public certificate allowed a known flag to fall at the next turn");
    ++result.proved_clear;
    if (const int value=score.score(move).total(); value>best) {
      best=value;
      result.public_pick=move;
    }
  }
  return result;
}

bool counterplay_root(const Play& game,const Rules& rules,const PublicModel& parent,Move actual,
                      int family,int focal,int desk,DecisionKind rival) {
  const auto view=observe(game.state,focal);
  auto after=game.state;
  step(after,actual,rules);
  const auto captures=exact_flag_captures(after,view,rules);
  if (captures.empty()) return false;
  const auto marks=counterplay_marks(view,game.histories[focal].history());
  const auto input=game.decision(parent.encoding);
  auto copy=game;
  const auto historical=peer(copy,rules,DecisionKind::TerminalHeuristic);
  const auto original_claim=public_flag_reply(view,marks,actual,rules);
  const auto old_claim=public_flag_reply(view,marks,historical,rules);
  expect_value(original_claim!=FlagReply::Clear,"false clear on played move");
  const auto scan=scan_counterplay(game,view,marks,input,rules);
  auto old_after=game.state;
  step(old_after,historical,rules);
  const bool old_safe=exact_flag_captures(old_after,view,rules).empty();
  const bool add=original_claim==FlagReply::Risk && old_claim!=FlagReply::Clear && scan.public_pick.has_value();
  int old_score=-2,new_score=-2,reply_takes=-1,from=kNone,to=kNone;
  if (add) {
    RootProbe pair{game,historical,*scan.public_pick,0};
    const auto scores=root_scores(pair,game,rules,parent,focal,rival);
    old_score=scores.first; new_score=scores.second;
    from=scan.public_pick->from; to=scan.public_pick->to;
  }
  auto reply=game;
  reply.apply(actual,rules);
  const auto chosen=move_for(reply,rules,parent,focal,rival);
  reply_takes=std::find(captures.begin(),captures.end(),chosen)!=captures.end();
  std::cout<<"COUNTERPLAY "<<family<<' '<<focal<<' '<<desk<<' '<<game.state.ply<<' '
           <<int(actual.from)<<' '<<int(actual.to)<<' '<<int(historical.from)<<' '<<int(historical.to)<<' '
           <<int(original_claim)<<' '<<int(old_claim)<<' '<<old_safe<<' '<<input.legal.size()<<' '
           <<scan.exact_safe<<' '<<scan.proved_clear<<' '<<from<<' '<<to<<' '<<reply_takes<<' '
           <<old_score<<' '<<new_score<<'\n';
  return true;
}

void audit_teacher_counterplay(const Rules& rules,const PublicModel& parent) {
  for (int family=0;family<16;++family) for (int desk=0;desk<2;++desk) {
    const int focal=family%kSeats;
    const auto rival=desk?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
    auto game=opening(881300+family,rules);
    int inspected=0,roots=0;
    while (game.state.result==Result::Ongoing && game.state.ply<750 && roots<2) {
      const auto move=move_for(game,rules,parent,focal,rival);
      if (game.state.to_move==focal) {
        ++inspected;
        roots+=counterplay_root(game,rules,parent,move,family,focal,desk,rival);
      }
      game.apply(move,rules);
    }
    std::cout<<"SCANNED "<<family<<' '<<focal<<' '<<desk<<' '<<inspected<<' '<<roots<<'\n';
  }
}
