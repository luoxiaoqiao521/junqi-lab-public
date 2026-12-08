constexpr int trajectory_families=12,trajectory_cap=144;

struct TraceEvidence {
  int family, arm, ply, legal, rank, parent_hit, next_capture, teacher_saves, public_saves, any_safe;
  Move teacher, student;
  float teacher_probability;
};

TraceEvidence probe_student_turn(const Play& game,const Rules& rules,const PublicModel& parent,
                                 const PublicModel& candidate,Move expert,int family,int arm) {
  const int focal=game.state.to_move;
  const auto input=game.decision(candidate.encoding);
  const auto at=std::find(input.legal.begin(),input.legal.end(),expert);
  expect_value(at!=input.legal.end(),"teacher action missing from focal observation");
  const auto index=static_cast<size_t>(at-input.legal.begin());
  const auto predict=predict_public(candidate,input);
  const size_t best=static_cast<size_t>(std::max_element(predict.policy.begin(),predict.policy.end())-predict.policy.begin());
  int rank=1;
  for (size_t i=0;i<predict.policy.size();++i)
    rank+=predict.policy[i]>predict.policy[index] || (predict.policy[i]==predict.policy[index] && i<index);
  const auto view=observe(game.state,focal);
  auto after=game.state;
  step(after,input.legal[best],rules);
  const bool exposed=!exact_flag_captures(after,view,rules).empty();
  TraceEvidence row{family,arm,game.state.ply,static_cast<int>(input.legal.size()),rank,
                    choose(parent,input)==index,exposed,0,0,0,expert,input.legal[best],predict.policy[index]};
  if (exposed) {
    after=game.state;
    step(after,expert,rules);
    row.teacher_saves=exact_flag_captures(after,view,rules).empty();
    const auto marks=counterplay_marks(view,game.histories[focal].history());
    const auto scan=scan_counterplay(game,view,marks,input,rules);
    row.any_safe=scan.exact_safe>0;
    row.public_saves=scan.proved_clear>0;
  }
  return row;
}

void run_student_trajectory(const Rules& rules,const PublicModel& parent,const PublicModel& child,
                            const std::string& rule_text,int family,int arm,std::vector<TraceEvidence>& rows) {
  const int focal=family%kSeats, episode=family*2+arm+1;
  const auto rival=family/4%2?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
  auto game=opening(898400+family,rules);
  const unsigned mask=1u<<focal;
  TeacherStream teacher{{},{},episode,mask};
  std::cout<<"{\"type\":\"continuation_start\",\"focal\":"<<focal<<",\"episode\":"<<episode
           <<",\"root_ply\":0,\"recipients\":"<<mask<<",\"forced_first\":0}"<<std::endl;
  arena_referee_init(game.state,rules,episode,rule_text,"1111");
  int queries=0,flag_lost=-1;
  const auto initial_view=observe(game.state,focal);
  while (game.state.result==Result::Ongoing && game.state.ply<trajectory_cap) {
    Move move{};
    if (game.state.to_move==focal) {
      const auto expert=teacher.request(game.state);
      const auto row=probe_student_turn(game,rules,parent,child,expert,family,arm);
      move=arm?row.student:expert;
      rows.push_back(row);
      ++queries;
    } else move=move_for(game,rules,parent,focal,rival);
    teacher.play(game,move,rules);
    if (flag_lost<0 && !retains_own_flag(game.state,initial_view)) flag_lost=game.state.ply;
  }
  std::cout<<"{\"type\":\"continuation_end\",\"episode\":"<<episode<<",\"score\":-1,\"baseline\":-1,\"plies\":"
           <<game.state.ply<<",\"external_turns\":"<<queries<<",\"focal_teacher_turns\":"<<queries
           <<",\"focal_teacher_agreement\":0,\"flag_lost\":"<<flag_lost<<'}'<<std::endl;
}

void audit_student_trajectories(const Rules& rules,const PublicModel& parent,const std::string& rule_text) {
  const auto child=load_public_model(arena_read().at("candidate").str(),rules_hash(rules));
  expect_value(parent.encoding==PublicEncoding::ActionInteraction && parent.encoding==child.encoding &&
               parent.weights!=child.weights,"expected frozen JQPV0003 imitation pair");
  std::vector<TraceEvidence> rows;
  for (int family=0;family<trajectory_families;++family) for (int arm=0;arm<2;++arm)
    run_student_trajectory(rules,parent,child,rule_text,family,arm,rows);
  for (const auto& r:rows)
    std::cout<<"{\"type\":\"trace\",\"family\":"<<r.family<<",\"arm\":"<<r.arm<<",\"ply\":"<<r.ply
             <<",\"legal\":"<<r.legal<<",\"rank\":"<<r.rank<<",\"parent_hit\":"<<r.parent_hit
             <<",\"exposed\":"<<r.next_capture<<",\"teacher_saves\":"<<r.teacher_saves
             <<",\"public_saves\":"<<r.public_saves<<",\"any_safe\":"<<r.any_safe
             <<",\"teacher\":["<<int(r.teacher.from)<<','<<int(r.teacher.to)<<"],\"student\":["
             <<int(r.student.from)<<','<<int(r.student.to)<<"],\"p\":"<<r.teacher_probability<<'}'<<std::endl;
  std::cout<<"{\"type\":\"trace_done\"}"<<std::endl;
}
