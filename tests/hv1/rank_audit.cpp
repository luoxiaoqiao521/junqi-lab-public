// Offline only. Compare two fitted forests on precisely the same
// completed-game targets, including the old champion-only fold.
#include "panel.h"
#include "forest.h"

namespace hv {
struct Labelled {
  float group,valid,truth,kind;
  Feature x;
};
static_assert(sizeof(Labelled)==58*sizeof(float));
struct Losses {
  int n=0;
  double loss[3]{};
  void add(const double* mass,const double* truth) {
    ++n;
    for (int i=0;i<3;++i) loss[i]-=std::log(truth[i]/mass[i]);
  }
  void print() const {
    expect_value(n>0,"no eligible examples");
    std::cout<<"{\"n\":"<<n<<",\"nll\":[";
    for (int i=0;i<3;++i) std::cout<<(i ? "," : "")<<loss[i]/n;
    std::cout<<"]}";
  }
};

int run(int argc,char** argv) {
  expect_value(argc==5,"features first second scale");
  const Panel panel; panel.print();
  Forest a(argv[2]),b(argv[3]);
  const double scale=.01*std::stoi(argv[4]);
  expect_value(scale>0 && a.enhanced() && b.enhanced(),"invalid rank comparison");
  const auto path="data/derived/hv1/"+std::string(argv[1])+".features";
  std::ifstream in(path,std::ios::binary);
  int group=-1,active=0;
  double z[3]{},hit[3]{};
  Losses all,played;
  auto flush=[&] {
    if (group<0) return;
    expect_value(std::abs(z[0]-1)<1e-5 && hit[0]>0,"incomplete rank group");
    all.add(z,hit);
    if (active) played.add(z,hit);
  };
  Labelled row;
  while (in.read(reinterpret_cast<char*>(&row),sizeof(row))) {
    if (!row.valid || row.kind<2) continue;
    if (int(row.group)!=group) {
      flush();
      expect_value(row.group>group,"out-of-order calibration group");
      group=int(row.group); active=int(row.kind)==3;
      for (int i=0;i<3;++i) hit[i]=z[i]=0;
    }
    const double p=row.x[4];
    const double weights[]={p,p*std::exp(scale*a.score(row.x)),p*std::exp(scale*b.score(row.x))};
    for (int i=0;i<3;++i) {
      z[i]+=weights[i];
      if (row.truth) { expect_value(!hit[i],"duplicate label"); hit[i]=weights[i]; }
    }
  }
  expect_value(in.eof() && !in.gcount(),"broken rank sample");
  flush();
  std::cout<<std::setprecision(9)<<"{\"event\":0,\"targets\":";
  all.print(); std::cout<<",\"active\":"; played.print(); std::cout<<"}"<<std::endl;
  return 0;
}
}
int main(int argc,char** argv) {
  try { return hv::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
