// Post-game labels only. No inference executable links this translation unit.
#include "panel.h"
#include "activity.h"
#include <future>
#include <deque>

namespace hv {
struct Example {
  float group,valid,truth,kind;
  Feature inputs;
};
static_assert(sizeof(Example)==sizeof(float)*(width+4));
struct Dataset {
  int roots=0,groups=0,attacks=0;
  std::vector<Example> data;
  void replay(const Panel& panel,int index) {
    const bool dark=bool(index%2);
    const auto& cfg=panel.cfg;
    const auto model=panel.model(dark);
    const auto d=panel.deal(0,index);
    std::ifstream in("data/derived/hv1/train-"+std::to_string(index)+".bin",std::ios::binary);
    int outcome=0;
    in.read(reinterpret_cast<char*>(&outcome),sizeof(outcome));
    expect_value(bool(in) && outcome>0,"missing completed game");
    State state;
    init_state(state,d.ranks,d.first,cfg.rules);
    std::vector<History> streams;
    for (int i=0;i<4;++i) streams.emplace_back(observe(state,i,mode(dark)));
    Activity trace;
    Rng rng(mix_seed(panel.seed+33,index));
    Move m;
    while (in.read(reinterpret_cast<char*>(&m),sizeof(m))) {
      expect_value(state.result==Result::Ongoing && is_legal(state,m),"replay legality");
      ++roots;
      const auto& h=streams[state.to_move];
      const auto& v=h.view;
      auto pos=dark ? do2::predict(h,model) : model.predict(h);
      // Select attackable opponents and a panel of other active pieces.
      // All selection uses only the prefix and an independent RNG.
      bool target[kNodes]{};
      std::vector<Move> moves;
      gen_moves(v,v.viewer,moves);
      for (auto take:moves) if (v.seat_at(take.to)>=0) target[take.to]=true;
      for (int n=0;n<kNodes;++n) {
        const int owner=v.seat_at(n);
        if (owner<0 || v.rank_at(n)!=Unknown || team_of(owner)==team_of(v.viewer)) continue;
        const auto& p=pos.at(n);
        if (p[Flag]>0 || *std::max_element(p.begin(),p.end())>=1.-1e-9) continue;
        const auto& t=trace.at[n];
        const bool active=t.moves>0 || t.defences>0;
        if (!target[n] && rng.below(active ? 5 : 50)!=0) continue;
        // Only this post-game branch ever looks at a referee label.
        const int y=state.rank_at[n];
        expect_value(p[y]>0,"label outside compatibility support");
        const int kind=2*int(target[n])+int(active);
        for (int r=Flag;r<RankCount;++r) if (p[r]) {
          data.push_back({float(groups),float(index%10>=8),float(r==y),float(kind),
                          features(v,h.personal,trace,n,p,r,dark)});
        }
        ++groups;
        attacks+=target[n];
      }
      const auto event=step(state,m,cfg.rules);
      trace.advance(h,m,event.outcome,model,cfg,true);
      for (auto& s:streams) s.advance(observe(state,s.view.viewer,mode(dark)),m,event.outcome,cfg.rules);
    }
    expect_value(in.eof() && in.gcount()==0 && int(state.result)==outcome,"incomplete training game");
  }
};

int run(int argc,char** argv) {
  expect_value(argc==3,"sample size and output tag");
  const Panel panel; panel.print();
  const int count=std::stoi(argv[1]),workers=panel.params.at("workers").integer();
  expect_value(count>=10 && count<=1500,"training count");
  const auto path="data/derived/hv1/"+std::string(argv[2])+".features";
  expect_value(!std::filesystem::exists(path),"features exist");
  std::ofstream out(path,std::ios::binary);
  std::deque<std::future<Dataset>> active;
  int next=0,n=0,targets=0,total=0;
  size_t rows=0;
  for (int i=0;i<count;++i) {
    while (next<count && int(active.size())<workers) {
      active.push_back(std::async(std::launch::async,[&,j=next++] {
        Dataset x; x.replay(panel,j); return x;
      }));
    }
    auto sample=active.front().get(); active.pop_front();
    for (auto& e:sample.data) e.group+=float(n);
    out.write(reinterpret_cast<const char*>(sample.data.data()),std::streamsize(sample.data.size()*sizeof(Example)));
    n+=sample.groups; targets+=sample.attacks; total+=sample.roots; rows+=sample.data.size();
  }
  out.close(); expect_value(bool(out),"features incomplete");
  std::cout<<"{\"event\":0,\"games\":"<<count<<",\"roots\":"<<total<<",\"groups\":"<<n
           <<",\"targets\":"<<targets<<",\"rows\":"<<rows<<",\"width\":"<<width<<"}"<<std::endl;
  return 0;
}
}
int main(int argc,char** argv) {
  try { return hv::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
