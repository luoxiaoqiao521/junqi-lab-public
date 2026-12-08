constexpr int short_families=24, short_ply_cap=440, reply_turn_cap=8;

struct ShortWindow {
  int immediate=0, first_enemy=-1, flag_retained=-1, replies=0, resolution=3;
};

bool retains_own_flag(const State& state,const Observation& root) {
  for (int n=0;n<kNodes;++n)
    if (root.seat_at(n)==root.viewer && root.rank_at(n)==Flag &&
        state.seat_at[n]==root.viewer && state.rank_at[n]==Flag) return true;
  return false;
}

ShortWindow short_window(Play game,Move first,const Rules& rules,const PublicModel& parent,
                         int focal,DecisionKind rival,bool referee_pressure) {
  const auto view=observe(game.state,focal);
  game.apply(first,rules);
  ShortWindow out;
  out.immediate=!exact_flag_captures(game.state,view,rules).empty();
  while (game.state.result==Result::Ongoing && game.state.to_move!=focal && out.replies<reply_turn_cap) {
    auto move=move_for(game,rules,parent,focal,rival);
    if (view.team(game.state.to_move)!=view.team(focal)) {
      const auto attacks=exact_flag_captures(game.state,view,rules);
      if (out.first_enemy<0) out.first_enemy=!attacks.empty();
      // A referee adversarial control only. Its choice is never offered to a player or learner.
      if (referee_pressure && !attacks.empty()) move=attacks.front();
    }
    game.apply(move,rules);
    ++out.replies;
    if (!retains_own_flag(game.state,view)) break;
  }
  if (!retains_own_flag(game.state,view)) out.resolution=1;
  else if (game.state.result==Result::Ongoing && game.state.to_move==focal) out.resolution=0;
  else if (game.state.result!=Result::Ongoing && game.state.result!=Result::Truncated) out.resolution=2;
  if (out.resolution!=3) out.flag_retained=out.resolution!=1;
  return out;
}

void short_root(const Play& initial,const Play& game,const std::vector<PrefixStep>& prefix,
               Move actual,const Rules& rules,const PublicModel& parent,int family,int desk,int lane) {
  const int focal=game.state.to_move;
  const auto view=observe(game.state,focal);
  const auto marks=counterplay_marks(view,game.histories[focal].history());
  const auto claim=public_flag_reply(view,marks,actual,rules);
  const auto input=game.decision(parent.encoding);
  const auto scan=scan_counterplay(game,view,marks,input,rules);
  const auto nominee=scan.public_pick;
  int attempts=0,matched=0;
  auto worlds=nominee?strict_generated_worlds(initial,prefix,RootProbe{game,actual,*nominee,0},rules,
                  focal,mix_seed(891010+family,uint64_t(desk)*uint64_t(short_ply_cap)+uint64_t(game.state.ply)),
                  attempts,matched):std::vector<Play>{};
  std::cout<<"SHORT_ROOT "<<family<<' '<<desk<<' '<<game.state.ply<<' '<<focal<<' '<<lane<<' '
           <<int(claim)<<' '<<input.legal.size()<<' '<<scan.exact_safe<<' '<<scan.proved_clear<<' '
           <<worlds.size()<<' '<<attempts<<' '<<matched<<' '<<int(actual.from)<<' '<<int(actual.to)<<' '
           <<(nominee?int(nominee->from):-1)<<' '<<(nominee?int(nominee->to):-1)<<'\n';
  for (size_t i=0;i<worlds.size();++i) for (int reply=0;reply<2;++reply) for (int pressure=0;pressure<2;++pressure) {
    const auto rival=reply?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
    const auto a=short_window(worlds[i],actual,rules,parent,focal,rival,pressure!=0);
    const auto b=short_window(worlds[i],*nominee,rules,parent,focal,rival,pressure!=0);
    expect_value(!b.immediate,"public Clear conflicted with a strict-world immediate reply");
    std::cout<<"SHORT_PAIR "<<family<<' '<<desk<<' '<<game.state.ply<<' '<<i<<' '<<reply<<' '<<pressure<<' '
             <<a.immediate<<' '<<b.immediate<<' '<<a.first_enemy<<' '<<b.first_enemy<<' '
             <<a.flag_retained<<' '<<b.flag_retained<<' '<<a.replies<<' '<<b.replies<<' '
             <<a.resolution<<' '<<b.resolution<<'\n';
  }
}

void audit_short_horizon(const Rules& rules,const PublicModel& parent) {
  for (int family=0;family<short_families;++family) for (int desk=0;desk<2;++desk) {
    const int focal=family%kSeats;
    const auto rival=desk?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
    const auto initial=opening(891010+family,rules);
    auto game=initial;
    std::vector<PrefixStep> prefix;
    int inspected=0,actual_cases=0,public_controls=0;
    while (game.state.ply<short_ply_cap && game.state.result==Result::Ongoing) {
      const auto move=move_for(game,rules,parent,focal,rival);
      if (game.state.to_move==focal) {
        ++inspected;
        const auto view=observe(game.state,focal);
        auto after=game.state;
        step(after,move,rules);
        const bool exposed=!exact_flag_captures(after,view,rules).empty();
        if (exposed && actual_cases<2) {
          short_root(initial,game,prefix,move,rules,parent,family,desk,1);
          ++actual_cases;
        } else if (!exposed && !public_controls && public_flag_reply(view,
                   counterplay_marks(view,game.histories[focal].history()),move,rules)==FlagReply::Risk) {
          short_root(initial,game,prefix,move,rules,parent,family,desk,0);
          ++public_controls;
        }
      }
      const auto event=game.apply(move,rules);
      prefix.push_back({event,observe(game.state,focal)});
    }
    std::cout<<"SHORT_SCAN "<<family<<' '<<desk<<' '<<inspected<<' '<<actual_cases<<' '<<public_controls<<'\n';
  }
}
