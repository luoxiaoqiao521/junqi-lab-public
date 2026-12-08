// Shared public trunk and two heads for the bounded two-generation pilot.
using WFeatures=std::array<float,m2::compact_width+6>;
constexpr size_t wHidden=12;
using WUnits=std::array<float,wHidden+1>;
using Wdl=std::array<float,3>;

WFeatures w_features(const Sparse& board,bool reveal) {
  const auto small=m2::summarize(board);
  WFeatures x{};
  std::copy(small.begin(),small.end(),x.begin());
  const size_t offset=small.size();
  x[offset]=float(reveal);
  for (int rel=0;rel<kSeats;++rel) {
    const bool visible=rel?small[rel*m2::per_seat+12]>0:small[m2::own+Marshal]==0;
    x[offset+1+rel]=float(reveal && visible && small[rel*m2::per_seat]>0);
    x[offset+5]=std::max(x[offset+5],x[offset+1+rel]);
  }
  return x;
}

struct WModel {
  std::array<WFeatures,wHidden> trunk{};
  std::array<Action,wHidden+1> policy{};
  std::array<WUnits,3> value{};
};

template<class V> void w_softmax(V& p) {
  const auto top=*std::max_element(p.begin(),p.end());
  float total=0.f;
  for (auto& z:p) {z=std::exp(z-top);total+=z;}
  for (auto& z:p) z/=total;
}

template<class A,class B> float w_dot(const A& a,const B& b) {
  return std::inner_product(a.begin(),a.end(),b.begin(),0.f);
}

struct WPredict {
  WUnits units{};
  Wdl wdl{};
  std::vector<float> pi;
};

WPredict w_forward(const WModel& model,const WFeatures& x,const std::vector<Action>& alternatives) {
  WPredict out;
  for (size_t h=0;h<wHidden;++h) out.units[h]=std::tanh(w_dot(model.trunk[h],x));
  out.units.back()=1.f;
  Action weights{};
  for (size_t h=0;h<=wHidden;++h) for (size_t j=0;j<weights.size();++j)
    weights[j]+=out.units[h]*model.policy[h][j];
  for (const auto& action:alternatives) out.pi.push_back(w_dot(weights,action));
  if (!out.pi.empty()) w_softmax(out.pi);
  for (size_t z=0;z<3;++z) out.wdl[z]=w_dot(model.value[z],out.units);
  w_softmax(out.wdl);
  return out;
}

struct WRow {
  WFeatures x{};
  std::vector<Action> actions;
  std::vector<float> target;
  int label=0;
};

void w_learn(WModel& m,const WRow& row,float rate) {
  const auto pred=w_forward(m,row.x,row.actions);
  WUnits dh{};
  Action dpolicy{};
  for (size_t a=0;a<row.actions.size();++a) for (size_t j=0;j<dpolicy.size();++j)
    dpolicy[j]+=(row.target[a]-pred.pi[a])*row.actions[a][j];
  for (size_t h=0;h<=wHidden;++h) {
    dh[h]=w_dot(dpolicy,m.policy[h]);
    for (size_t j=0;j<dpolicy.size();++j) m.policy[h][j]+=rate*pred.units[h]*dpolicy[j];
    for (int z=0;z<3;++z) {
      const float dv=float(row.label==z)-pred.wdl[z];
      dh[h]+=dv*m.value[z][h];
      m.value[z][h]+=rate*dv*pred.units[h];
    }
  }
  for (size_t h=0;h<wHidden;++h) {
    const float d=rate*dh[h]*(1-pred.units[h]*pred.units[h]);
    for (size_t j=0;j<row.x.size();++j) m.trunk[h][j]+=d*row.x[j];
  }
}

void w_save(const WModel& m,const std::string& path) {
  std::ofstream out(path,std::ios::binary);
  out.write("JQW11A01",8);
  out.write(reinterpret_cast<const char*>(&m),sizeof(m));
  out.close();
  expect_value(bool(out),"could not save pilot model");
}

WModel w_load(const std::string& path) {
  std::ifstream in(path,std::ios::binary);
  char tag[8]; WModel m;
  expect_value(bool(in.read(tag,8)) && std::string(tag,8)=="JQW11A01","wrong pilot model header");
  expect_value(bool(in.read(reinterpret_cast<char*>(&m),sizeof(m))) && in.peek()==EOF,"incomplete pilot model");
  return m;
}

using WTimer=std::chrono::steady_clock;
double w_seconds(WTimer::time_point start) {
  return std::chrono::duration<double>(WTimer::now()-start).count();
}

void w_cold(char** args) {
  WModel model;
  std::mt19937 rng(9110101);
  for (auto& layer:model.trunk) for (auto& z:layer) z=std::uniform_real_distribution<float>(-.06f,.06f)(rng);
  const std::array<Families,2> data{{read_manifest(args[3]),read_manifest(args[4])}};
  const std::array<TrainingFamilies,2> groups{{usable(data[0],true),usable(data[1],true)}};
  int phases_seen[2][2]{};
  const auto start=WTimer::now();
  for (int i=0;i<3200;++i) {
    const int rule=i%2;
    const auto& game=sample_from(sample_from(groups[rule],rng),rng);
    const unsigned seat=sample_from(game.seats,rng);
    std::vector<int> available;
    for (int phase=0;phase<phases;++phase) if (!game.trajectory->samples[seat*phases+phase].empty()) available.push_back(phase);
    const auto& row=sample_from(game.trajectory->samples[seat*phases+sample_from(available,rng)],rng);
    WRow example{w_features(row.board,rule!=0),row.action,std::vector<float>(row.action.size()),points(game.trajectory->result,seat)};
    ++phases_seen[rule][example.x.back()>0];
    example.target[row.choice]=1;
    w_learn(model,example,.007f);
  }
  w_save(model,args[5]);
  const auto loaded=w_load(args[5]);
  expect_value(std::memcmp(&loaded,&model,sizeof(model))==0,"pilot weights changed on reload");
  std::cout<<"{\"updates\":3200,\"seconds\":"<<w_seconds(start)<<",\"reveal_pre\":"<<phases_seen[1][0]
           <<",\"reveal_post\":"<<phases_seen[1][1]<<"}\n";
}

void w_write_row(std::ostream& out,const WRow& row) {
  out<<row.label<<' '<<row.actions.size();
  for (auto x:row.x) out<<' '<<x;
  for (size_t a=0;a<row.actions.size();++a) {
    out<<' '<<row.target[a];
    for (float x:row.actions[a]) out<<' '<<x;
  }
  out<<'\n';
}

void w_train(char** args) {
  auto model=w_load(args[3]);
  std::ifstream in(args[4]);
  std::vector<WRow> rows;
  int label=0; size_t n=0;
  while (in>>label>>n) {
    expect_value(label>=0 && label<=2 && n>0 && n<=kNodes*kNodes,"invalid search row");
    WRow r{{},std::vector<Action>(n),std::vector<float>(n),label};
    for (auto& x:r.x) in>>x;
    for (size_t a=0;a<n;++a) {
      in>>r.target[a];
      for (auto& x:r.actions[a]) in>>x;
    }
    expect_value(bool(in) && std::abs(std::accumulate(r.target.begin(),r.target.end(),0.)-1)<.001,"invalid search distribution");
    rows.push_back(std::move(r));
  }
  expect_value(!rows.empty() && in.eof(),"no usable pilot targets");
  const auto start=WTimer::now();
  std::mt19937 rng(911101);
  for (int e=0;e<3;++e) {
    std::shuffle(rows.begin(),rows.end(),rng);
    for (const auto& row:rows) w_learn(model,row,.0015f);
  }
  w_save(model,args[5]);
  std::cout<<"{\"rows\":"<<rows.size()<<",\"updates\":"<<3*rows.size()<<",\"seconds\":"<<w_seconds(start)<<"}\n";
}
