constexpr int target_fit_families=16,target_eval_families=8,target_prefix_cap=144;

PublicModel zero_extend_target(const PublicModel& base) {
  expect_value(base.encoding==PublicEncoding::ActionInteraction,"ablation needs the JQPV0003 baseline");
  PublicModel target(PublicEncoding::TargetContext);
  const auto from=public_head_shape(base.encoding),to=public_head_shape(target.encoding);
  std::copy_n(base.weights.begin(),from.bias,target.weights.begin());
  std::copy_n(base.weights.begin()+from.bias,from.actions,target.weights.begin()+to.bias);
  std::copy(base.weights.begin()+from.value,base.weights.end(),target.weights.begin()+to.value);
  return target;
}

void verify_equal_target_initialization(const PublicModel& base,const PublicModel& target,PublicDecision input) {
  const auto expanded=predict_public(target,input);
  input.encoding=base.encoding;
  const auto original=predict_public(base,input);
  expect_value(expanded.policy==original.policy && expanded.value==original.value,
               "zero target channels altered the legacy initial model");
}

void emit_target_coverage(const std::vector<PublicExample>& rows,int family) {
  int hq=0,flag=0,moved=0,contrast=0;
  for (const auto& row:rows) {
    const auto& preferred=row.input.action[row.preferred];
    hq+=preferred[pv_target_hq]!=0.f;
    flag+=preferred[pv_target_flag]!=0.f;
    moved+=preferred[pv_target_moved]!=0.f;
    contrast+=std::any_of(row.input.action.begin(),row.input.action.end(),[&](const auto& features) {
      return !std::equal(preferred.begin()+pv_interaction_width,preferred.end(),features.begin()+pv_interaction_width);
    });
  }
  std::cout<<"{\"type\":\"target_coverage\",\"family\":"<<family<<",\"rows\":"<<rows.size()
           <<",\"hq\":"<<hq<<",\"flag\":"<<flag<<",\"moved\":"<<moved<<",\"contrast\":"<<contrast<<'}'<<std::endl;
}

void audit_target_ablation(const Rules& rules,const PublicModel& parent,const std::string& rule_text) {
  auto old=parent,target=zero_extend_target(parent);
  std::vector<std::vector<PublicExample>> games;
  for (int family=0;family<target_fit_families+target_eval_families;++family)
    games.push_back(imitation_game(family,target,rules,rule_text,905100,target_prefix_cap,1));
  expect_value(!games.front().empty(),"missing teacher states for matched ablation");
  verify_equal_target_initialization(parent,target,games.front().front().input);
  int rows=0,updates=0;
  for (int epoch=0;epoch<3;++epoch) for (int family=0;family<target_fit_families;++family) {
    auto& samples=games[family];
    expect_value(!samples.empty(),"training family produced no teacher actions");
    const float rate=.72f/static_cast<float>(samples.size());
    for (auto& row:samples) {
      row.input.encoding=old.encoding;
      expect_value(update_public_model(old,row,rate,PublicFit::PolicyOnly),"old action update missing");
      row.input.encoding=target.encoding;
      expect_value(update_public_model(target,row,rate,PublicFit::PolicyOnly),"target action update missing");
      ++updates;
    }
    if (!epoch) rows+=static_cast<int>(samples.size());
  }
  const auto hash=rules_hash(rules);
  save_public_model("matched-old.bin",old,hash);
  save_public_model("matched-target.bin",target,hash);
  expect_value(load_public_model("matched-old.bin",hash).weights==old.weights &&
               load_public_model("matched-target.bin",hash).weights==target.weights,"ablation reload mismatch");
  std::cout<<"{\"type\":\"target_fit\",\"rows\":"<<rows<<",\"per_arm_updates\":"<<updates<<'}'<<std::endl;
  for (int i=target_fit_families;i<target_fit_families+target_eval_families;++i)
    emit_target_coverage(games[i],i);
  for (int i=target_fit_families;i<target_fit_families+target_eval_families;++i)
    emit_imitation_holdout(games[i],i,old,target);
  for (int i=0;i<imitation_match_families;++i) emit_imitation_game(i,rules,old,target,906200);
  std::cout<<"{\"type\":\"target_done\"}"<<std::endl;
}
