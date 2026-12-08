// Trusted label IO and offline belief evaluation. The predictor itself only accepts projected inputs.
using BeliefRows=std::vector<m2belief::Datum>;
using BeliefSeats=std::array<BeliefRows,kSeats>;
using BeliefGroups=std::vector<std::vector<BeliefSeats>>;

void write_labels(const BeliefSeats& seats,const std::string& path) {
  std::ofstream out(path,std::ios::binary);
  out.write("JQBL0001",8);
  for (const auto& rows:seats) {
    pv_write_u32(out,uint32_t(rows.size()));
    for (const auto& row:rows) {
      out.write(reinterpret_cast<const char*>(row.features.data()),row.features.size()*sizeof(float));
      out.write(reinterpret_cast<const char*>(row.stock.data()),row.stock.size()*sizeof(float));
      pv_write_u32(out,row.allowed);
      pv_write_u32(out,uint32_t(row.truth));
    }
  }
  out.close();
  expect_value(bool(out),"belief labels write failed");
}

BeliefSeats read_labels(const std::string& path) {
  std::ifstream in(path,std::ios::binary);
  char header[8]{};
  in.read(header,8);
  expect_value(std::memcmp(header,"JQBL0001",8)==0,"belief labels format mismatch");
  BeliefSeats seats;
  for (auto& rows:seats) {
    const auto count=pv_read_u32(in);
    expect_value(count<=10000u,"belief label budget exceeded");
    rows.resize(count);
    for (auto& row:rows) {
      in.read(reinterpret_cast<char*>(row.features.data()),row.features.size()*sizeof(float));
      in.read(reinterpret_cast<char*>(row.stock.data()),row.stock.size()*sizeof(float));
      row.allowed=pv_read_u32(in);
      row.truth=int(pv_read_u32(in));
      expect_value(bool(in) && row.truth>=Flag && row.truth<RankCount && (row.allowed&(1u<<row.truth)) &&
                   row.allowed<=all_evidence_ranks,"bad trusted belief label");
    }
  }
  expect_value(in.peek()==EOF,"belief labels unexpected tail");
  return seats;
}

BeliefGroups belief_groups(const std::string& manifest) {
  std::ifstream in(manifest);
  BeliefGroups all;
  unsigned family=0;
  std::string path;
  while(in>>family>>std::quoted(path)) {
    expect_value(family<=all.size(),"belief manifest is not grouped");
    if (family==all.size()) all.emplace_back();
    all[family].push_back(read_labels(path));
  }
  expect_value(in.eof() && all.size()==32,"belief fit requires 32 authorized families");
  return all;
}

void audit_belief(const m2belief::Head& model,const Rules& rules) {
  Rng rng(912262);
  for (int viewer=0;viewer<kSeats;++viewer) {
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    for (auto& layout:layouts) generate_layout(layout,rng);
    State base;
    init_state(base,layouts,viewer,rules);
    for (int seat:{viewer^1,viewer^2}) {
      auto& row=layouts[seat];
      bool valid=false;
      for (int i=0;i<kPiecesPerSeat && !valid;++i) for (int j=i+1;j<kPiecesPerSeat && !valid;++j) {
        if (row[i]==row[j] || row[i]==Flag || row[j]==Flag) continue;
        std::swap(row[i],row[j]);
        valid=valid_layout(row);
        if (!valid) std::swap(row[i],row[j]);
      }
      expect_value(valid,"vacuous belief fixture");
      State masked;
      init_state(masked,layouts,viewer,rules);
      Game first_game(base),other(masked);
      for (int cut=0;cut<2;++cut) {
        const auto a=observe(first_game.state,viewer), b=observe(other.state,viewer);
        for (int n=0;n<kNodes;++n) if (a.seat_at(n)>=0 && a.rank_at(n)==Unknown) {
          const auto x=m2belief::encode(a,first_game.history[viewer].history(),n);
          const auto y=m2belief::encode(b,other.history[viewer].history(),n);
          const auto p=model.forward(x).probabilities,q=model.forward(y).probabilities;
          expect_value(std::memcmp(p.data(),q.data(),sizeof(p))==0,"hidden rank changed belief posterior");
        }
        if (cut==0) shared_prefix(first_game,other,rules);
      }
      for (int n=0;n<kPiecesPerSeat;++n) row[n]=base.rank_at[layout_slot_node(seat,n)];
    }
  }
}

void train_belief(const Rules& rules,const std::string& manifest,const std::string& path) {
  const auto families=belief_groups(manifest);
  m2belief::Head model;
  std::mt19937 rng(912262);
  model.init(rng);
  int total=0;
  for (const auto& family:families) for (const auto& game:family) for (const auto& rows:game)
    total+=int(rows.size());
  expect_value(total>0,"empty belief supervision");
  for (int step=0;step<2048;++step) {
    for (int n=0;n<64;++n) {
      const auto& seats=sample_from(sample_from(families,rng),rng);
      std::vector<int> allowed;
      for (int seat=0;seat<kSeats;++seat) if (!seats[seat].empty()) allowed.push_back(seat);
      expect_value(!allowed.empty(),"missing belief training seat");
      model.accumulate(sample_from(seats[sample_from(allowed,rng)],rng));
    }
    model.update(64);
  }
  const auto hash=rules_hash(rules);
  m2belief::write_head(model,path,hash);
  const auto saved=m2belief::load_head(path,hash);
  audit_belief(saved,rules);
  std::cout<<"{\"labels\":"<<total<<",\"updates\":"<<model.updates
           <<",\"bitwise_isolation_cases\":16}\n";
}

using SlotPrior=std::array<m2belief::RankProb,30>;
SlotPrior site_prior(const std::string& path) {
  std::ifstream in(path);
  SlotPrior prior;
  for (auto& row:prior) for (auto& value:row)
    expect_value(bool(in>>value) && std::isfinite(value) && value>=.55f && value<=1.8f,
                 "invalid static belief prior multiplier");
  expect_value((in>>std::ws).eof(),"unexpected static belief prior tail");
  return prior;
}

void verify_belief(const Rules& rules,const std::string& path) {
  const auto model=m2belief::load_head(path,rules_hash(rules));
  audit_belief(model,rules);
  std::cout<<"{\"bitwise_isolation_cases\":16}\n";
}

m2belief::RankProb stock_prior(const m2belief::Datum& row,const SlotPrior& prior) {
  auto weights=row.stock;
  if (row.features[15] && !row.features[16]) {
    auto a=std::max_element(row.features.begin(),row.features.begin()+6);
    auto b=std::max_element(row.features.begin()+6,row.features.begin()+11);
    const auto cell=(a-row.features.begin())*5+(b-row.features.begin()-6);
    for (int r=Flag;r<RankCount;++r) weights[r]*=prior[cell][r];
  }
  for (auto& w:weights) w=std::log(std::max(w,1e-4f));
  return m2belief::masked_softmax(weights,row.allowed);
}

void score_belief(const Rules& rules,const std::string& labels,const std::string& model_path,
                  const std::string& prior_path) {
  const auto model=m2belief::load_head(model_path,rules_hash(rules));
  const auto prior=site_prior(prior_path);
  const auto seats=read_labels(labels);
  std::array<double,3> tally{};
  int observers=0;
  size_t examples=0;
  for (const auto& group:seats) {
    std::array<double,3> partial{};
    size_t taken=0;
    for (const auto& row:group) if (!row.features[35]) {
      partial[0]+=m2belief::weight_loss(model.forward(row).probabilities,row.truth);
      partial[1]+=m2belief::weight_loss(m2belief::masked_softmax({},row.allowed),row.truth);
      partial[2]+=m2belief::weight_loss(stock_prior(row,prior),row.truth);
      ++taken;
    }
    if (!taken) continue;
    for (size_t i=0;i<tally.size();++i) tally[i]+=partial[i]/double(taken);
    examples+=taken;
    ++observers;
  }
  expect_value(observers>0,"no held-out enemy belief labels");
  std::cout<<std::setprecision(12)<<"{\"nll\":"<<tally[0]/observers<<",\"uniform_nll\":"<<tally[1]/observers
           <<",\"inventory_prior_nll\":"<<tally[2]/observers<<",\"enemy_labels\":"<<examples<<"}\n";
}
