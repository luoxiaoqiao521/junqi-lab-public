// Private commands included by the M1 referee after its shared dataset and fixture code.

Tower load_policy(const std::string& path,uint64_t rules) {
  std::ifstream in(path,std::ios::binary);
  char magic[8]{};
  in.read(magic,8);
  const uint64_t low=pv_read_u32(in),high=pv_read_u32(in);
  const auto a=pv_read_u32(in),b=pv_read_u32(in),h=pv_read_u32(in);
  expect_value(std::memcmp(magic,"JQPA0001",8)==0 && (low | (high<<32))==rules &&
      ((a==48 && b==24) || (a==24 && b==12)) && (h==actions || h==pv_target_context_width),
      "invalid ablation policy header");
  Tower policy{int(h),int(a),int(b)};
  for (auto* layer:{&policy.a,&policy.b,&policy.head}) {
    in.read(reinterpret_cast<char*>(layer->weights.data()),layer->weights.size()*sizeof(float));
    expect_value(bool(in) && std::all_of(layer->weights.begin(),layer->weights.end(),
      [](float w) { return std::isfinite(w); }),"invalid ablation policy weights");
  }
  expect_value(in.peek()==EOF,"ablation policy trailing bytes");
  return policy;
}

void save_policy(const Tower& policy,const std::string& path,uint64_t rules) {
  std::ofstream out(path,std::ios::binary);
  out.write("JQPA0001",8);
  for (unsigned v:{uint32_t(rules),uint32_t(rules>>32),uint32_t(policy.a.outputs),
                   uint32_t(policy.b.outputs),uint32_t(policy.head.outputs)}) pv_write_u32(out,v);
  for (const auto* layer:{&policy.a,&policy.b,&policy.head})
    out.write(reinterpret_cast<const char*>(layer->weights.data()),layer->weights.size()*sizeof(float));
  out.close();
  expect_value(bool(out),"failed saving ablation policy");
}

bool same_policy(const Tower& a,const Tower& b) {
  const auto identical=[](const Layer& l,const Layer& r) {
    return l.weights.size()==r.weights.size() &&
        std::memcmp(l.weights.data(),r.weights.data(),l.weights.size()*sizeof(float))==0;
  };
  return identical(a.a,b.a) && identical(a.b,b.b) && identical(a.head,b.head);
}

void train_policy(const Rules& rules,const std::string& data,const std::string& path,
                  const std::string& variant,const std::string& reference) {
  expect_value(variant=="full" || variant=="sgd" || variant=="narrow" ||
               variant=="cross" || variant=="generated","unknown M1 ablation");
  const auto dataset=read_manifest(data);
  std::mt19937 init_rng(910799),sample_rng(910799);
  Model model;
  model.policy=Tower(variant=="cross"?pv_target_context_width:actions,
                     variant=="narrow"?24:48,variant=="narrow"?12:24);
  model.policy.init(init_rng);
  const int rows=train(model.policy,dataset,false,sample_rng,970,variant!="sgd");
  const auto hash=rules_hash(rules);
  if (variant=="full") {
    Model frozen;
    model_io(frozen,reference,hash,false);
    expect_value(same_policy(model.policy,frozen.policy),"full-policy matched control failed bitwise");
  } else if (variant!="generated") {
    expect_value(rows==3882,"M1 ablation did not use the frozen policy dataset");
  }
  save_policy(model.policy,path,hash);
  const auto loaded=load_policy(path,hash);
  expect_value(same_policy(model.policy,loaded),"M1 ablation policy reload differs");
  model.policy=loaded;
  audit_isolation(model,rules);
  std::cout<<"{\"updates\":970,\"rows\":"<<rows<<",\"bitwise_isolation_cases\":16,\"variant\":\""
           <<variant<<"\",\"reference_reproduced\":"<<(variant=="full"?"true":"false")<<"}\n";
}

std::string layout_text(const int8_t (&layout)[kSeats][kPiecesPerSeat]) {
  std::ostringstream out;
  for (const auto& seat:layout) for (int rank:seat) out<<rank<<' ';
  return out.str();
}

void generate_fit(const std::string& folder,uint64_t seed,int count) {
  expect_value(count>0 && count<=40,"invalid generated M1 table count");
  Rng rng(seed);
  int8_t boards[40][kSeats][kPiecesPerSeat]{};
  int last=-1;
  std::vector<std::string> seen;
  for (int table=0;table<count;++table) {
    int family=-1;
    expect_value(bool(std::cin>>family) && family>=0 && family<count &&
                 (family==last || family==last+1),"invalid generated M1 family");
    auto& board=boards[family];
    std::string text;
    if (family!=last) {
      for (auto& seat:board) generate_layout(seat,rng);
      text=layout_text(board);
    } else {
      bool found=false;
      for (int trial=0;trial<512 && !found;++trial) {
        auto& layout=board[rng.below(kSeats)];
        const auto a=rng.below(kPiecesPerSeat),b=rng.below(kPiecesPerSeat);
        if (layout[a]==layout[b]) continue;
        std::swap(layout[a],layout[b]);
        text=layout_text(board);
        found=valid_layout(layout) && std::find(seen.begin(),seen.end(),text)==seen.end();
        std::swap(layout[a],layout[b]);
      }
      expect_value(found,"no distinct generated near-neighbor");
    }
    expect_value(std::find(seen.begin(),seen.end(),text)==seen.end(),"duplicate generated M1 table");
    seen.push_back(text);
    const auto path=std::filesystem::path(folder)/(std::to_string(table)+".txt");
    std::ofstream out(path);
    out<<text<<'\n';
    out.close();
    expect_value(bool(out),"generated opening write failed");
    last=family;
  }
}
