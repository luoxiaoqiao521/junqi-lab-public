#include "../sim/replay.h"
#include "../sim/public_policy_value_input.h"
#include "../core/layout.h"
#include "m2_value_summary.h"
#include "m1_sample_io.h"

namespace {
using namespace m2;
constexpr std::array<int,5> epochs{1,2,4,6,8};
constexpr std::array<float,10> temperatures{.5f,1.f,2.f,4.f,8.f,16.f,32.f,64.f,128.f,0.f};
constexpr int batch=32;

struct Row {
  Summary x;
  float target;
  double weight;
};
using Rows=std::vector<Row>;
using Families=std::vector<Rows>;

Rows compact_rows(const Windows& windows,int result) {
  Rows rows;
  int seat_count=0;
  for (int seat=0;seat<kSeats;++seat)
    for (int p=0;p<phases;++p) if (!windows[seat*phases+p].empty()) { ++seat_count; break; }
  for (int seat=0;seat<kSeats;++seat) {
    const float target=result==int(Result::Draw)?.5f:float(result==1+team_of(seat));
    int reached=0;
    for (int p=0;p<phases;++p) reached+=!windows[seat*phases+p].empty();
    for (int p=0;p<phases;++p) {
      const auto& w=windows[seat*phases+p];
      for (const auto& row:w) rows.push_back({summarize(row.board),target,1./(seat_count*reached*double(w.size()))});
    }
  }
  return rows;
}

Families fit_rows(const std::string& manifest) {
  std::ifstream in(manifest);
  std::array<std::vector<Rows>,32> tables;
  int group=0,result=0,total=0;
  std::string path;
  while (in>>group>>result>>std::quoted(path)) {
    expect_value(group>=0 && group<int(tables.size()),"invalid compact fit family");
    ++total;
    if (result>=1 && result<=3) tables[group].push_back(compact_rows(load_samples(path),result));
  }
  expect_value(in.eof() && total==160,"wrong compact fit collection coverage");
  Families families(tables.size());
  for (size_t i=0;i<tables.size();++i) {
    expect_value(!tables[i].empty(),"compact fit family has no natural result");
    for (const auto& table:tables[i]) for (auto row:table) {
      row.weight/=double(tables[i].size());
      families[i].push_back(row);
    }
  }
  return families;
}

struct Draws {
  std::vector<const Row*> rows;
  std::discrete_distribution<size_t> sample;
  std::mt19937 rng{911806};
  Draws(const Families& all,int held) {
    std::vector<double> weights;
    for (size_t i=0;i<all.size();++i) if (held<0 || int(i)%4!=held)
      for (const auto& row:all[i]) { rows.push_back(&row); weights.push_back(row.weight); }
    sample=std::discrete_distribution<size_t>(weights.begin(),weights.end());
  }

  void fit(Compact& model,int epoch) {
    const int target=int(rows.size())*epoch/batch;
    while (model.updates<target) {
      for (int n=0;n<batch;++n) {
        const auto& row=*rows[sample(rng)];
        model.lesson(row.x,row.target);
      }
      model.update(batch);
    }
  }
};

struct Forecast { float z,y; double w; };

void forecast(std::vector<Forecast>& out,const Compact& model,const Families& all,int held) {
  for (size_t i=0;i<all.size();++i) if (int(i)%4==held)
    for (const auto& row:all[i]) out.push_back({model.forward(row.x).logit,row.target,row.weight});
}

double error(const std::vector<Forecast>& rows,float temp,bool nll) {
  double sum=0., weight=0.;
  for (const auto& row:rows) {
    const double z=temp==0.f?0.:double(row.z)/temp;
    const double p=1./(1.+std::exp(-z));
    sum+=row.w*(nll?std::max(0.,z)-row.y*z+std::log1p(std::exp(-std::abs(z))):(p-row.y)*(p-row.y));
    weight+=row.w;
  }
  return sum/weight;
}

void save(Compact& model,const std::string& path,uint64_t rules) {
  std::ofstream out(path,std::ios::binary);
  out.write("JQCV0001",8);
  pv_write_u32(out,uint32_t(rules));
  pv_write_u32(out,uint32_t(rules>>32));
  out.write(reinterpret_cast<const char*>(&model.temperature),sizeof(float));
  for (const auto* layer:{&model.a,&model.b,&model.head})
    out.write(reinterpret_cast<const char*>(layer->weights.data()),layer->weights.size()*sizeof(float));
  out.close();
  expect_value(bool(out),"compact model write failed");
}

struct Visible {
  State state;
  PublicPrefix history;
  int viewer;
  Visible(const State& start,int viewer_):state(start),history(observe(start,viewer_)),viewer(viewer_) {}

  Summary input(const Rules& rules) const {
    const auto frame=encode_public_decision(observe(state,viewer),history.history(),rules.ccw,PublicEncoding::TargetContext);
    return summarize(nonzero(frame.board));
  }

  void apply(Move move,const Rules& rules) {
    const auto before=observe(state,viewer);
    const auto event=step(state,move,rules);
    history.advance(before,observe(state,viewer),move,event.outcome,event.skipped_mask,event.eliminated_mask,rules);
  }
};

void common_prefix(Visible& one,Visible& other,const Rules& rules) {
  for (int i=0;i<kSeats;++i) {
    std::vector<Move> legal;
    legal_moves(one.state,legal);
    const auto move=std::find_if(legal.begin(),legal.end(),[&](Move m) {
      return one.state.seat_at[m.to]==kNone && is_legal(other.state,m);
    });
    expect_value(move!=legal.end(),"compact fixture lacks shared move");
    one.apply(*move,rules);
    other.apply(*move,rules);
    expect_value(one.state.to_move==other.state.to_move,"compact fixture changed public actor");
  }
}

bool swap_ranks(int8_t (&layout)[kPiecesPerSeat]) {
  for (int i=0;i<kPiecesPerSeat;++i) for (int j=i+1;j<kPiecesPerSeat;++j) {
    if (layout[i]==layout[j] || layout[i]==Flag || layout[j]==Flag) continue;
    std::swap(layout[i],layout[j]);
    if (valid_layout(layout)) return true;
    std::swap(layout[i],layout[j]);
  }
  return false;
}

int isolation(const Compact& model,const Rules& rules) {
  Rng rng(911806);
  int count=0;
  for (int viewer=0;viewer<kSeats;++viewer) {
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    for (auto& layout:layouts) generate_layout(layout,rng);
    State true_start;
    init_state(true_start,layouts,viewer,rules);
    for (int seat:{viewer^1,viewer^2}) {
      expect_value(swap_ranks(layouts[seat]),"compact swap vacuous");
      State replacement;
      init_state(replacement,layouts,viewer,rules);
      Visible a(true_start,viewer),b(replacement,viewer);
      for (int phase=0;phase<2;++phase) {
        const auto x=a.input(rules),y=b.input(rules);
        const auto p=model.predict(x),q=model.predict(y);
        const auto z=model.forward(x).logit,w=model.forward(y).logit;
        expect_value(std::memcmp(x.data(),y.data(),sizeof(x))==0 &&
                     std::memcmp(&p,&q,sizeof(float))==0 && std::memcmp(&z,&w,sizeof(float))==0,
                     "compact summary or probability changes under hidden rank replacement");
        ++count;
        if (phase==0) common_prefix(a,b,rules);
      }
      for (int i=0;i<kPiecesPerSeat;++i) layouts[seat][i]=true_start.rank_at[layout_slot_node(seat,i)];
    }
  }
  return count;
}

Compact fresh() {
  Compact model;
  std::mt19937 rng(911806);
  model.init(rng);
  return model;
}

void fit(const Rules& rules,const std::string& manifest,const std::string& path) {
  const auto all=fit_rows(manifest);
  std::array<std::vector<Forecast>,epochs.size()> validation;
  for (int fold=0;fold<4;++fold) {
    auto model=fresh();
    Draws sampler(all,fold);
    for (size_t at=0;at<epochs.size();++at) {
      sampler.fit(model,epochs[at]);
      forecast(validation[at],model,all,fold);
    }
  }
  std::array<double,epochs.size()> cv{};
  std::transform(validation.begin(),validation.end(),cv.begin(),
      [](const auto& rows) { return error(rows,1.f,false); });
  const size_t best=size_t(std::min_element(cv.begin(),cv.end())-cv.begin());
  auto model=fresh();
  auto loss=std::numeric_limits<double>::infinity();
  for (float t:temperatures) {
    const auto candidate=error(validation[best],t,true);
    if (candidate<loss) { loss=candidate; model.temperature=t; }
  }
  Draws sampler(all,-1);
  sampler.fit(model,epochs[best]);
  double empirical=0.;
  for (const auto& family:all) for (const auto& row:family) empirical+=row.weight*row.target;
  save(model,path,rules_hash(rules));
  const auto reloaded=load_compact(path,rules_hash(rules));
  const int cases=isolation(reloaded,rules);
  std::cout<<std::setprecision(12)<<"{\"epochs\":"<<epochs[best]<<",\"temperature\":"<<model.temperature
           <<",\"fit_mean\":"<<empirical/double(all.size())<<",\"rows\":"<<sampler.rows.size()
           <<",\"updates\":"<<model.updates<<",\"isolation_cases\":"<<cases<<",\"oof_brier\":[";
  for (size_t i=0;i<cv.size();++i) std::cout<<(i?",":"")<<cv[i];
  std::cout<<"],\"oof_calibrated_brier\":"<<error(validation[best],model.temperature,false)<<"}\n";
}

void calibrate(const Rules& rules,const std::string& input,const std::string& model_path,
               int result,double prior) {
  const auto model=load_compact(model_path,rules_hash(rules));
  const auto rows=compact_rows(load_samples(input),result);
  double raw=0.,scaled=0.,fixed=0.,empirical=0.;
  for (const auto& row:rows) {
    const auto z=model.forward(row.x).logit;
    const double p=model.temperature==0.f?.5:sigmoid(z/model.temperature);
    const double a=sigmoid(z)-row.target,b=p-row.target,c=.5-row.target,d=prior-row.target;
    raw+=row.weight*a*a;
    scaled+=row.weight*b*b;
    fixed+=row.weight*c*c;
    empirical+=row.weight*d*d;
  }
  std::cout<<std::setprecision(12)<<"{\"raw_mse\":"<<raw<<",\"mse\":"<<scaled<<",\"constant_mse\":"<<fixed
           <<",\"fitted_mse\":"<<empirical<<",\"rows\":"<<rows.size()<<"}\n";
}

void emit_forecasts(const Rules& rules,const std::string& input,const std::string& model_path,int result) {
  expect_value(result>=int(Result::Team0Wins) && result<=int(Result::Draw),"non-natural value target");
  const auto model=load_compact(model_path,rules_hash(rules));
  const auto rows=compact_rows(load_samples(input),result);
  expect_value(!rows.empty(),"missing public value observations");
  std::cout<<std::setprecision(17)<<'[';
  for (size_t i=0;i<rows.size();++i) {
    const auto& row=rows[i];
    if (i) std::cout<<',';
    std::cout<<'['<<model.predict(row.x)<<','<<row.target<<','<<row.weight<<']';
  }
  std::cout<<"]\n";
}
}

int main(int argc,char** args) {
  try {
    expect_value(argc==5 || argc==6 || argc==7,"bad compact command shape");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(args[2]),rules,error),"invalid compact rules");
    const std::string mode=args[1];
    if (argc==5 && mode=="fit") fit(rules,args[3],args[4]);
    else if (argc==6 && mode=="forecasts") emit_forecasts(rules,args[3],args[4],std::stoi(args[5]));
    else if (argc==7 && mode=="calibrate") calibrate(rules,args[3],args[4],std::stoi(args[5]),std::stod(args[6]));
    else throw std::invalid_argument("bad compact mode");
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
