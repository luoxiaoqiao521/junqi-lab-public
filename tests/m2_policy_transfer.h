// Private Wave 2B commands. Only projected samples reach this trainer.

struct TransferCell {
  Families families;
  TrainingFamilies usable_groups;
  int rows=0, flag_opportunities=0, flag_choices=0;
  explicit TransferCell(const std::string& filename):families(read_manifest(filename)),
      usable_groups(usable(families,false)) {
    expect_value(usable_groups.size()==32,"dual-policy fit must retain all 32 families per cell");
    for (const auto& family:families) for (const auto& table:family) for (const auto& window:table.samples)
      for (const auto& row:window) {
        ++rows;
        flag_choices+=row.action[row.choice][pv_target_flag]!=0.f;
        flag_opportunities+=std::any_of(row.action.begin(),row.action.end(),[](const Action& a) {
          return a[pv_target_flag]!=0.f;
        });
      }
  }

  void lesson(Tower& tower,std::mt19937& rng) const {
    const auto& game=sample_from(sample_from(usable_groups,rng),rng);
    const auto seat=sample_from(game.seats,rng);
    std::vector<unsigned> reached;
    for (unsigned phase=0;phase<phases;++phase)
      if (!game.trajectory->samples[seat*phases+phase].empty()) reached.push_back(phase);
    const auto& row=sample_from(game.trajectory->samples[seat*phases+sample_from(reached,rng)],rng);
    policy_lesson(tower,row.board,row.action,row.choice);
  }
};

void train_dual(const Rules& dark,const std::string& reveal_path,
                const std::string& manifest_dir,const std::string& model_path) {
  Rules reveal;
  std::string error;
  expect_value(parse_rules(read_text(reveal_path),reveal,error),"invalid dual reveal rules");
  const auto hash=dual_policy_profile(dark,reveal);
  const auto source=std::filesystem::path(manifest_dir);
  std::array<TransferCell,4> cells{
    TransferCell((source/"cell0.txt").string()),TransferCell((source/"cell1.txt").string()),
    TransferCell((source/"cell2.txt").string()),TransferCell((source/"cell3.txt").string())};
  Model model;
  std::mt19937 weights(910799),rng(912267);
  model.policy.init(weights);
  for(int step=0;step<970;++step) {
    // Exactly eight decisions per cell in each batch.
    for (const auto& cell:cells) for (int n=0;n<8;++n) cell.lesson(model.policy,rng);
    model.policy.update(32);
  }
  save_policy(model.policy,model_path,hash);
  const auto reloaded=load_policy(model_path,hash);
  expect_value(same_policy(reloaded,model.policy),"dual-policy reload differs");
  model.policy=reloaded;
  audit_isolation(model,dark,true);
  audit_isolation(model,reveal,true);
  std::cout<<"{\"updates\":970,\"bitwise_isolation_cases\":32,\"cells\":[";
  for (size_t i=0;i<cells.size();++i) {
    const auto& cell=cells[i];
    std::cout<<(i?",{":"{")<<"\"rows\":"<<cell.rows<<",\"flag_opportunities\":"<<cell.flag_opportunities
             <<",\"flag_choices\":"<<cell.flag_choices<<'}';
  }
  std::cout<<"]}\n";
}
