// A supervised teacher-action probe. Fitting never receives terminal returns.
constexpr int imitation_fit_families=12, imitation_eval_families=8, imitation_match_families=24;
constexpr int imitation_plies=126;

std::vector<PublicExample> imitation_game(int family,const PublicModel& parent,const Rules& rules,
                                         const std::string& rule_text,uint64_t seed=895100,
                                         int cap=imitation_plies,int every=7) {
  const int episode=family+1;
  auto game=opening(seed+family,rules);
  TeacherStream teacher{{},{},episode,15};
  std::cout<<"{\"type\":\"continuation_start\",\"focal\":0,\"episode\":"<<episode
           <<",\"root_ply\":0,\"recipients\":15,\"forced_first\":0}"<<std::endl;
  arena_referee_init(game.state,rules,episode,rule_text,"1111");
  std::vector<PublicExample> rows;
  while (game.state.result==Result::Ongoing && game.state.ply<cap) {
    const auto move=teacher.request(game.state);
    if (game.state.ply%every==family%every) {
      auto input=game.decision(parent.encoding);
      const auto action=std::find(input.legal.begin(),input.legal.end(),move);
      expect_value(action!=input.legal.end(),"v3 teaching action is missing from the observation");
      const auto index=static_cast<size_t>(action-input.legal.begin());
      rows.push_back({std::move(input),index,0.f,true,true});
    }
    teacher.play(game,move,rules);
  }
  // Native prefixes end intentionally. No match result enters their labels.
  std::cout<<"{\"type\":\"continuation_end\",\"episode\":"<<episode
           <<",\"score\":-1,\"baseline\":-1,\"plies\":"<<game.state.ply
           <<",\"external_turns\":"<<game.state.ply
           <<",\"focal_teacher_turns\":0,\"focal_teacher_agreement\":0}"<<std::endl;
  return rows;
}

void imitation_gradient_control(const PublicModel& parent,const PublicExample& example) {
  auto low=parent,high=parent;
  auto sample=example;
  sample.team_return=0.f;
  const bool a=update_public_model(low,sample,.01f,PublicFit::PolicyOnly);
  sample.team_return=1.f;
  const bool b=update_public_model(high,sample,.01f,PublicFit::PolicyOnly);
  const auto boundary=static_cast<size_t>(public_head_shape(parent.encoding).value);
  expect_value(a && b && low.weights==high.weights &&
               std::equal(parent.weights.cbegin()+boundary,parent.weights.cend(),low.weights.cbegin()+boundary),
               "supervised action update used a return or touched value weights");
}

void emit_imitation_holdout(const std::vector<PublicExample>& samples,int family,
                            const PublicModel& parent,const PublicModel& candidate) {
  int parent_hits=0,candidate_hits=0;
  double parent_nll=0,candidate_nll=0;
  for (const auto& row:samples) {
    auto input=row.input;
    input.encoding=parent.encoding;
    const auto a=predict_public(parent,input);
    input.encoding=candidate.encoding;
    const auto b=predict_public(candidate,input);
    parent_hits+=size_t(std::max_element(a.policy.begin(),a.policy.end())-a.policy.begin())==row.preferred;
    candidate_hits+=size_t(std::max_element(b.policy.begin(),b.policy.end())-b.policy.begin())==row.preferred;
    parent_nll-=std::log(std::max(a.policy[row.preferred],1e-30f));
    candidate_nll-=std::log(std::max(b.policy[row.preferred],1e-30f));
  }
  std::cout<<"{\"type\":\"imitation_eval\",\"family\":"<<family<<",\"rows\":"<<samples.size()
           <<",\"parent_hits\":"<<parent_hits<<",\"candidate_hits\":"<<candidate_hits
           <<",\"parent_nll\":"<<parent_nll<<",\"candidate_nll\":"<<candidate_nll<<'}'<<std::endl;
}

void emit_imitation_game(int family,const Rules& rules,const PublicModel& parent,const PublicModel& candidate,
                         uint64_t seed=896200) {
  const int focal=family%kSeats;
  const auto rival=family/4%2?DecisionKind::FlagRoute:DecisionKind::TerminalHeuristic;
  const auto start=opening(seed+family,rules);
  auto trace=start;
  int first_difference=0;
  while (trace.state.result==Result::Ongoing && trace.state.ply<continuation_cap) {
    const auto move=move_for(trace,rules,parent,focal,rival);
    if (trace.state.to_move==focal) {
      const auto input=trace.decision(candidate.encoding);
      if (!(move==input.legal[choose(candidate,input)])) { first_difference=trace.state.ply+1; break; }
    }
    trace.apply(move,rules);
  }
  const int a=bounded_legacy(start,rules,parent,focal,rival);
  const int b=bounded_legacy(start,rules,candidate,focal,rival);
  std::cout<<"{\"type\":\"imitation_match\",\"family\":"<<family<<",\"desk\":"<<(family/4%2)
           <<",\"first_change\":"<<first_difference<<",\"parent_points\":"<<a
           <<",\"candidate_points\":"<<b<<'}'<<std::endl;
}

void audit_teacher_imitation(const Rules& rules,const PublicModel& parent,const std::string& rule_text) {
  std::vector<std::vector<PublicExample>> samples;
  for (int i=0;i<imitation_fit_families+imitation_eval_families;++i)
    samples.push_back(imitation_game(i,parent,rules,rule_text));
  expect_value(!samples.front().empty(),"imitation lacked teacher moves");
  imitation_gradient_control(parent,samples.front().front());
  auto child=parent;
  int updates=0,total=0;
  for (int epoch=0;epoch<4;++epoch) for (int family=0;family<imitation_fit_families;++family) {
    for (const auto& row:samples[family]) updates+=update_public_model(child,row,.006f,PublicFit::PolicyOnly);
    if (!epoch) total+=static_cast<int>(samples[family].size());
  }
  const auto hash=rules_hash(rules);
  save_public_model("policy-imitation.bin",child,hash);
  const auto loaded=load_public_model("policy-imitation.bin",hash);
  const auto cut=public_head_shape(parent.encoding).value;
  expect_value(updates==4*total && updates>0 && loaded.weights==child.weights && loaded.weights!=parent.weights &&
               std::equal(parent.weights.cbegin()+cut,parent.weights.cend(),loaded.weights.cbegin()+cut),
               "supervised policy weights did not reload with a frozen value head");
  std::cout<<"{\"type\":\"imitation_fit\",\"rows\":"<<total<<",\"updates\":"<<updates<<'}'<<std::endl;
  for (int i=imitation_fit_families;i<imitation_fit_families+imitation_eval_families;++i)
    emit_imitation_holdout(samples[i],i,parent,loaded);
  for (int i=0;i<imitation_match_families;++i) emit_imitation_game(i,rules,parent,loaded);
  std::cout<<"{\"type\":\"imitation_done\"}"<<std::endl;
}
