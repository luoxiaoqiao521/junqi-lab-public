// Referee only. The network sees no game keys, labels, oracle decisions or outcomes.
#include "joint_features.h"
#include "record.h"
#include <future>
#include <atomic>
namespace hv2 {
struct Sample { std::vector<JItem> items; std::vector<uint8_t> truth; int ply,viewer; };

std::vector<Sample> collect(const Panel& panel,const FrozenParts& fp,const Belief3& champ,int id) {
  const auto r=Record::load(Record::path("j0",1,id));
  expect_value(r.dark==1 && r.split==0 && r.index==id,"expected joint training record");
  const auto d=panel.deal(0,id);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(4);
  for (int v=0;v<4;++v) seats.emplace_back(observe(s,v,mode(true)),true);
  std::vector<Sample> out;
  const size_t offset=mix_seed(93480121,id)%13;
  for (size_t i=0;i<r.moves.size();++i) {
    if (i%13==offset) {
      Position root;
      auto items=joint_root(fp,champ,seats[s.to_move],root);
      std::vector<uint8_t> labels;
      for (auto& x:items) {
        const int t=s.rank_at[x.node];
        expect_value(t>=0 && t<RankCount && root.at(x.node)[t]>0,"incompatible training label");
        labels.push_back(uint8_t(t));
      }
      out.push_back({std::move(items),std::move(labels),int(i),s.to_move});
    }
    const auto m=r.moves[i];
    expect_value(s.result==Result::Ongoing && is_legal(s,m),"invalid training prefix");
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<4;++j) seats[j].advance(observe(s,j,mode(true)),e.move,e.outcome,fp.policy);
  }
  expect_value(int(s.result)==r.result,"training record result drift");
  return out;
}

int dump(int argc,char** argv) {
  expect_value(argc==4 && std::string(argv[3])=="32","model prefix workers");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const Belief3 champ(argv[1],0.);
  const std::string prefix=argv[2];
  for (const auto* suffix:{".x",".y",".keys"}) expect_value(!std::filesystem::exists(prefix+suffix),"existing dump");
  std::ofstream xf(prefix+".x",std::ios::binary),yf(prefix+".y",std::ios::binary),keys(prefix+".keys",std::ios::binary);
  std::vector<std::promise<std::vector<Sample>>> jobs(1600);
  std::atomic<int> next{0};
  std::vector<std::future<void>> threads;
  for (int w=0;w<32;++w) threads.push_back(std::async(std::launch::async,[&]{
    for (;;) {
      const int j=next.fetch_add(1);
      if (j>=1600) return;
      try { jobs[j].set_value(collect(panel,fp,champ,9400+j)); }
      catch (...) { jobs[j].set_exception(std::current_exception()); }
    }
  }));
  int n=0,roots=0,empty=0;
  for (int j=0;j<1600;++j) {
    const auto samples=jobs[j].get_future().get();
    for (auto& g:samples) {
      if (g.items.empty()) { ++empty; continue; }
      const int data[]={9400+j,g.ply,g.viewer,int(g.items.size())};
      keys.write(reinterpret_cast<const char*>(data),sizeof(data));
      for (auto& item:g.items) {
        const float slot=float(item.slot);
        xf.write(reinterpret_cast<const char*>(&slot),sizeof(float));
        xf.write(reinterpret_cast<const char*>(item.x.data()),sizeof(item.x));
      }
      yf.write(reinterpret_cast<const char*>(g.truth.data()),std::streamsize(g.truth.size()));
      ++roots; n+=int(g.items.size());
    }
  }
  for (auto& t:threads) t.get();
  xf.close(); yf.close(); keys.close();
  expect_value(xf && yf && keys && n>0 && roots>0,"joint data integrity");
  std::cout<<"{\"games\":1600,\"roots\":"<<roots<<",\"rows\":"<<n<<",\"empty\":"<<empty<<",\"features\":"<<JCols<<"}\n";
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::dump(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
