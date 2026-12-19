// Offline referee evaluation. Scores are emitted only after both observation-only predictions.
#include "joint_model.h"
#include "arena.h"

namespace hv2 {
struct Ref { JItems items; std::vector<Row> base,expected; };
template<class T> void take(std::ifstream& f,T& out) {
  f.read(reinterpret_cast<char*>(&out),sizeof(out));
  expect_value(bool(f),"short parity data");
}

void parity(const JointModel& model,const std::string& prefix,const std::string& ref) {
  std::ifstream x(prefix+".x",std::ios::binary),keys(prefix+".keys",std::ios::binary);
  std::ifstream y(ref,std::ios::binary);
  int count=0;
  std::vector<Ref> tests(128);
  for (auto& t:tests) {
    std::array<int,4> key{};
    take(keys,key);
    expect_value(key[0]>=9400 && key[0]<11000 && key[3]>0 && key[3]<=JSlots,"reference group");
    for (int j=0;j<key[3];++j) {
      float slot;
      take(x,slot);
      JItem item{int(slot),-1,{}};
      take(x,item.x);
      t.items.push_back(item);
      Row p{},q{};
      for (int r=0;r<RankCount;++r) {
        float a;
        take(y,a);
        expect_value(std::isfinite(a) && a>=0 && a<=1,"parity reference");
        p[r]=item.x[r]; q[r]=a;
      }
      t.base.push_back(p); t.expected.push_back(q);
      ++count;
    }
  }
  expect_value(y.peek()==std::char_traits<char>::eof(),"trailing parity probabilities");
  const auto diff=parallel<double>(128,32,[&](int i){
    const auto& t=tests[i];
    const auto p=model.predict(t.items,t.base);
    double err=0.;
    for (size_t j=0;j<p.size();++j) for (int r=0;r<RankCount;++r)
      err=std::max(err,std::abs(p[j][r]-t.expected[j][r]));
    return err;
  });
  const double worst=*std::max_element(diff.begin(),diff.end());
  expect_value(worst<1e-4,"joint C++/torch mismatch");
  std::cout<<std::setprecision(12)<<"{\"roots\":128,\"rows\":"<<count<<",\"max_error\":"<<worst<<"}\n";
}

struct Case { std::string group; int index=0,ply=0; };
struct Scored {
  int mover=-1;
  std::array<int,3> n{},wrong_base{},wrong_new{};
  std::array<double,3> ref{},net{};
  double max_column_error=0.;
};
Scored evaluate(const Panel& panel,const FrozenParts& fp,const Belief3& champ,const JointModel& model,const Case& c) {
  const auto r=Record::load(Record::path("h4",1,c.index));
  expect_value(c.group=="h4" && r.index==c.index && r.dark==1 && r.split==1 && c.index>=2000 &&
               c.index<2400 && c.ply>=0 && size_t(c.ply)<r.moves.size(),"joint evaluation panel");
  const auto d=panel.deal(1,c.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(4);
  for (int v=0;v<4;++v) seats.emplace_back(observe(s,v,mode(true)),true);
  for (int i=0;i<c.ply;++i) {
    const auto e=step(s,r.moves[i],panel.cfg.rules);
    for (int j=0;j<4;++j) seats[j].advance(observe(s,j,mode(true)),e.move,e.outcome,fp.policy);
  }
  const auto& listener=seats[s.to_move];
  Position root;
  const auto items=joint_root(fp,champ,listener,root);
  auto changed=root;
  model.apply(changed,items);
  expect_value(changed.pub==root.pub,"joint changed public probabilities");
  Scored out;
  out.mover=s.to_move;
  std::array<Row,3> drift{};
  const auto confident_error=[](const Row& p,int y){
    auto i=std::max_element(p.begin(),p.end());
    return *i>.8 && int(i-p.begin())!=y;
  };
  for (const auto& item:items) {
    const int k=item.slot/kPiecesPerSeat,n=item.node;
    const auto& p=root.at(n);
    const auto& q=changed.at(n);
    const int y=s.rank_at[n];  // referee label, after both predictions
    expect_value(y>=0 && y<RankCount && listener.history.view.rank_at(n)==Unknown,"invalid evaluation item");
    out.ref[k]-=std::log(std::max(p[y],1e-9));
    out.net[k]-=std::log(std::max(q[y],1e-9));
    out.wrong_base[k]+=confident_error(p,y);
    out.wrong_new[k]+=confident_error(q,y);
    ++out.n[k];
    for (int l=0;l<RankCount;++l) drift[k][l]+=q[l]-p[l];
  }
  for (auto& row:drift) for (double z:row) out.max_column_error=std::max(out.max_column_error,std::abs(z));
  return out;
}

template<class T> void array3(const std::array<T,3>& a) {
  std::cout<<"["<<a[0]<<","<<a[1]<<","<<a[2]<<"]";
}
int run(int argc,char** argv) {
  expect_value(argc==6 && std::string(argv[5])=="32","parity|eval model row-prefix|champ ref|cases workers");
  const JointModel model(argv[2]);
  if (std::string(argv[1])=="parity") { parity(model,argv[3],argv[4]); return 0; }
  expect_value(std::string(argv[1])=="eval","invalid evaluation mode");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const Belief3 champ(argv[3],0.);
  std::ifstream in(argv[4]);
  std::vector<Case> cases;
  for (Case c; in>>c.group>>c.index>>c.ply;) cases.push_back(c);
  expect_value(in.eof() && cases.size()==500,"incomplete evaluation panel");
  const auto rows=parallel<Scored>(500,32,[&](int i){ return evaluate(panel,fp,champ,model,cases[i]); });
  for (int i=0;i<500;++i) {
    const auto& r=rows[i];
    std::cout<<std::setprecision(16)<<"{\"index\":"<<cases[i].index<<",\"ply\":"<<cases[i].ply
             <<",\"mover\":"<<r.mover<<",\"n\":"; array3(r.n);
    std::cout<<",\"base\":"; array3(r.ref);
    std::cout<<",\"net\":"; array3(r.net);
    std::cout<<",\"wrong_base\":"; array3(r.wrong_base);
    std::cout<<",\"wrong_new\":"; array3(r.wrong_new);
    std::cout<<",\"column_drift\":"<<r.max_column_error<<"}\n";
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
