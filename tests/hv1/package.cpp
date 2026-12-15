// Compile the standalone player interface first. Only this installation
// and integration test executable needs the deal generator.
#include "frozen.h"
#include "panel.h"
#include "isolation.h"
#include <future>

namespace hv {
int compare(const Panel& panel,const Bundle& runtime,const Policy& arena,int i) {
  std::ifstream in("data/derived/hv1/train-"+std::to_string(i)+".bin",std::ios::binary);
  int result=0;
  in.read(reinterpret_cast<char*>(&result),sizeof(result));
  expect_value(bool(in) && result>0 && i%2==int(arena.dark),"finished record");
  const auto d=panel.deal(0,i);
  const auto vis=mode(arena.dark);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> original;
  std::vector<Player> adapter;
  for (int j=0;j<kSeats;++j) {
    const auto v=observe(s,j,vis);
    original.emplace_back(v,arena.dark);
    adapter.emplace_back(runtime,v);
  }
  int equal=0;
  for (Move m;in.read(reinterpret_cast<char*>(&m),sizeof(m));) {
    const int seat=s.to_move;
    expect_value(s.result==Result::Ongoing && is_legal(s,m),"replay coverage");
    if (s.ply%37==(i/10)%4) {
      const auto x=original[seat].choose(arena);
      const auto y=adapter[seat].choose();
      expect_value(identical(x,y) && is_legal(s,y.move),"player adapter drift");
      ++equal;
    }
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) {
      const auto v=observe(s,j,vis);
      original[j].advance(v,m,e.outcome,arena);
      adapter[j].advance(v,m,e.outcome);
    }
  }
  expect_value(equal && in.eof() && !in.gcount() && result==int(s.result),"incomplete replay");
  return equal;
}

// Report panel coverage: deals, layout rows, families and first movers.
template<class Plan>
static int coverage(const Panel& panel,const Plan& plan) {
  const int n=plan.at("pairs").integer();
  expect_value(plan.at("split").integer()==2 && n>=100 && n<=2000,"missing final panel");
  std::set<int> rows;
  std::set<Layout> families;
  std::set<std::array<int,4>> deals;
  int starts[4]{},related=0;
  for (int i=0;i<n;++i) {
    const auto d=panel.deal(2,i);
    std::set<Layout> local;
    std::array<int,4> indices{};
    for (int j=0;j<kSeats;++j) {
      const int key=d.indices[j];
      rows.insert(key); indices[j]=key;
      families.insert(panel.keys[key]); local.insert(panel.keys[key]);
    }
    ++starts[d.first];
    deals.insert(indices); related+=local.size()<4;
  }
  std::cout<<"{\"event\":0,\"pairs\":"<<n<<",\"unique_deals\":"<<deals.size()
           <<",\"rows\":"<<rows.size()<<",\"families\":"<<families.size()
           <<",\"within_deal_family_reuse\":"<<related<<",\"first\":[";
  for (int s=0;s<4;++s) std::cout<<(s ? "," : "")<<starts[s];
  std::cout<<"]}"<<std::endl;
  return 0;
}

int run(int argc,char** argv) {
  expect_value(argc==2,"prepare, verify or coverage");
  const Panel panel; panel.print();
  const std::string stage=argv[1],path="data/derived/hv1/opening.counts";
  if (stage=="prepare") {
    if (!std::filesystem::exists(path)) {
      std::ofstream f(path,std::ios::binary);
      f.write(reinterpret_cast<const char*>(panel.counts),sizeof(panel.counts));
      f.close();
      expect_value(bool(f),"prior export");
    }
    OpeningPrior::Counts copy[2];
    std::ifstream f(path,std::ios::binary);
    f.read(reinterpret_cast<char*>(copy),sizeof(copy));
    expect_value(bool(f) && f.peek()==std::char_traits<char>::eof() &&
                 std::equal(copy,copy+2,panel.counts),"installed priors mismatch");
    std::cout<<"{\"event\":0,\"priors_verified\":2}"<<std::endl;
    return 0;
  }
  const auto plan=parse_json(read_text("tests/hv1/final.json"));
  if (stage=="coverage") return coverage(panel,plan);
  expect_value(stage=="verify","unknown action");
  for (int m=0;m<2;++m) {
    const bool dark=m!=0;
    const auto& item=plan.at(dark ? "four_dark" : "double_open");
    const Bundle runtime(dark);
    const auto prior=panel.model(dark);
    const Forest forest(item.at("weights").str());
    const Policy p{panel.cfg,prior,forest,dark,item.at("profile").str(),.01*item.at("scale").integer()};
    std::vector<std::future<int>> active;
    for (int i=0;i<8;++i) {
      active.push_back(std::async(std::launch::async,[&,i] {
        return compare(panel,runtime,p,10*i+8+m);
      }));
    }
    int n=0;
    for (auto& job:active) n+=job.get();
    std::cout<<"{\"event\":"<<m<<",\"dark\":"<<m<<",\"adapter_matches\":"<<n<<"}"<<std::endl;
  }
  return 0;
}
}
int main(int argc,char** argv) {
  try { return hv::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
