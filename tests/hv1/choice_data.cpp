// Off-line response calibration from the training partition only.
#include "panel.h"
#include "player.h"
#include "choice_features.h"
#include <future>
#include <deque>

namespace hv {
struct Item {
  float root,action,valid,yes,weight,prior;
  ChoiceFeatures x;
};
static_assert(sizeof(Item)==sizeof(float)*(choice_width+6));

struct Sample {
  int turns=0,actions=0;
  std::vector<Item> data;
  void collect(const Position& p,const Config& cfg,Move label,int truth,bool hold,Rng& rng) {
    const ReplyLaw law(p,cfg,false,.35);
    Context context(p,cfg,law);
    int found=0;
    for (int i=0;i<law.size;++i) {
      const auto& h=law.pieces[i];
      for (int j=h.begin;j<h.end;++j) {
        const auto& m=law.list[j];
        const auto a=m.action.move;
        Row base=m.conditional;
        temper(base,h.alpha,.5);
        const auto delta=context.prices.gain(context.side,a.from,a.to,m.action.route);
        for (int r=Bomb;r<RankCount;++r) if (base[r]>0) {
          const double prior=m.action.weight*base[r];
          const bool yes=a==label && r==truth;
          found+=yes;
          // Unbiased importance weighting of non-chosen alternatives.
          // Keep the complete joint distribution on the diagnostic fold.
          const double inclusion=hold || yes ? 1. : std::min(1.,.001+28.*prior);
          if (double(rng.next()>>11)*0x1p-53>=inclusion) continue;
          const double w=prior/inclusion;
          data.push_back({float(turns),float(actions+j),float(hold),float(yes),float(w),float(prior),
                          context.get(h,m,base,delta,r)});
        }
      }
    }
    expect_value(found==1,"missing observed route/rank pair");
    ++turns; actions+=int(law.list.size());
  }
  void replay(const Panel& panel,int index,const Forest& forest) {
    const bool dark=bool(index%2);
    const auto& cfg=panel.cfg;
    const auto prior=panel.model(dark);
    const auto d=panel.deal(0,index);
    std::ifstream in("data/derived/hv1/train-"+std::to_string(index)+".bin",std::ios::binary);
    int result=0;
    in.read(reinterpret_cast<char*>(&result),sizeof(result));
    expect_value(bool(in) && result>0,"missing completion");
    State s;
    init_state(s,d.ranks,d.first,cfg.rules);
    std::vector<History> h;
    for (int i=0;i<4;++i) h.emplace_back(observe(s,i,mode(dark)));
    Activity trace;
    Rng rng(mix_seed(panel.seed+90,index));
    Move m;
    while (in.read(reinterpret_cast<char*>(&m),sizeof(m))) {
      expect_value(is_legal(s,m),"invalid replay");
      const int actor=s.to_move;
      int viewer=(actor+1)%4;
      if (s.out[viewer]) viewer^=2;
      auto snapshot=h[viewer];
      snapshot.view.turn=viewer;
      auto p=dark ? do2::predict(snapshot,prior) : prior.predict(snapshot);
      refine(p,snapshot,trace,forest,dark,1.1);
      p.board.to_move=int8_t(actor);
      collect(p,cfg,m,s.rank_at[m.from],index%10>=8,rng);
      const auto e=step(s,m,cfg.rules);
      trace.advance(h[viewer],m,e.outcome,prior,cfg,forest.enhanced());
      for (auto& t:h) t.advance(observe(s,t.view.viewer,mode(dark)),m,e.outcome,cfg.rules);
    }
    expect_value(in.eof() && int(s.result)==result,"incomplete calibration replay");
  }
};

int run(int argc,char** argv) {
  expect_value(argc==4,"games model output");
  const Panel panel; panel.print();
  const int n=std::stoi(argv[1]);
  const Forest forest(argv[2]);
  const auto path="data/derived/hv1/"+std::string(argv[3])+".choice";
  expect_value(!std::filesystem::exists(path) && n>0 && n<=1000,"sample parameters");
  std::ofstream out(path,std::ios::binary);
  std::deque<std::future<Sample>> active;
  int turns=0,actions=0;
  size_t rows=0;
  auto finish=[&] {
    auto f=active.front().get(); active.pop_front();
    for (auto& row:f.data) { row.root+=float(turns); row.action+=float(actions); }
    out.write(reinterpret_cast<const char*>(f.data.data()),std::streamsize(f.data.size()*sizeof(Item)));
    rows+=f.data.size(); turns+=f.turns; actions+=f.actions;
  };
  for (int i=0;i<n;++i) {
    active.push_back(std::async(std::launch::async,[&,i] {
      Sample game; game.replay(panel,i,forest); return game;
    }));
    if (int(active.size())==panel.params.at("workers").integer()) finish();
  }
  while (!active.empty()) finish();
  out.close();
  expect_value(bool(out) && actions<(1<<24),"calibration row index");
  std::cout<<"{\"event\":0,\"games\":"<<n<<",\"turns\":"<<turns
    <<",\"actions\":"<<actions<<",\"rows\":"<<rows<<"}"<<std::endl;
  return 0;
}
}
int main(int argc,char** argv) {
  try { return hv::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
