// Audit the probability of the NEXT observed champion choice. Reconstruct
// only completed training games. Labels never enter the reply model.
#include "panel.h"
#include "player.h"
#include "reply.h"
#include <future>
#include <deque>

namespace hv {
constexpr double settings[]={.08,.18,.35,.65,1.1,1.7,.35,.35,.35};
constexpr double pooling[]={1.,1.,1.,1.,1.,1.,.25,.50,.75};
constexpr int columns=2+int(std::size(settings));
struct Loss {
  double nll=0,rank=0,top=0,attack=0,observed=0;
  int count=0;
  void add(double prob,double best,double truth,double hit,bool collision) {
    expect_value(prob>=0 && prob<=1.00001 && hit>=0 && hit<=1.00001,"forecast probability");
    nll-=std::log(std::max(prob,1e-15));
    rank-=std::log(std::max(truth,1e-15));
    top+=prob==best; attack+=hit; observed+=collision; ++count;
  }
  void merge(const Loss& b) {
    nll+=b.nll; rank+=b.rank; top+=b.top; attack+=b.attack; observed+=b.observed; count+=b.count;
  }
  void print() const {
    std::cout<<"["<<count<<","<<nll/count<<","<<rank/count<<","<<top/count<<","
             <<attack/count<<","<<observed/count<<"]";
  }
};
struct Audit {
  Loss scores[2][columns]{};
  void inspect(const History& past,const Activity& trace,const BeliefPackage& prior,
               const Config& cfg,const Forest& forest,bool dark,Move observed,int label) {
    const int actor=past.view.turn;
    auto belief=past;
    belief.view.turn=belief.view.viewer;
    auto p=dark ? do2::predict(belief,prior) : prior.predict(belief);
    p.board.to_move=int8_t(actor);
    const bool hit=p.board.seat_at[observed.to]>=0;
    for (int version=0;version<columns;++version) {
      double n=0,best=0,chosen=0,rank=0,capture=0;
      if (version==1) refine(p,belief,trace,forest,dark,1.1);
      if (version<2) {
        for (const auto& a:do1::actions(p,true,cfg)) {
          n+=a.weight; best=std::max(best,a.weight);
          if (p.board.seat_at[a.move.to]>=0) capture+=a.weight;
          if (a.move==observed) {
            chosen=a.weight;
            rank=p.at(observed.from)[label]/mass(p.at(observed.from),a.route);
          }
        }
      } else {
        const ReplyLaw law(p,cfg,false,settings[version-2]);
        for (const auto& m:law.list) {
          const auto& a=m.action;
          n+=a.weight; best=std::max(best,a.weight);
          if (p.board.seat_at[a.move.to]>=0) capture+=a.weight;
          if (a.move==observed) {
            chosen=a.weight;
            auto row=m.conditional;
            temper(row,p.at(observed.from),pooling[version-2]);
            rank=row[label];
          }
        }
      }
      expect_value(n>0 && chosen>0 && rank>0,"missing observed move or rank");
      scores[0][version].add(chosen/n,best/n,rank,capture/n,hit);
      if (hit) scores[1][version].add(chosen/n,best/n,rank,capture/n,true);
    }
  }
  void replay(const Panel& panel,int index,const Forest& model) {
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
    Move m;
    while (in.read(reinterpret_cast<char*>(&m),sizeof(m))) {
      expect_value(is_legal(s,m),"bad replay");
      const int actor=s.to_move;
      int viewer=(actor+1)%4;
      if (s.out[viewer]) viewer^=2;
      expect_value(!s.out[viewer],"no live opposite seat");
      inspect(h[viewer],trace,prior,cfg,model,dark,m,s.rank_at[m.from]);
      const auto e=step(s,m,cfg.rules);
      trace.advance(h[viewer],m,e.outcome,prior,cfg,model.enhanced());
      for (auto& t:h) t.advance(observe(s,t.view.viewer,mode(dark)),m,e.outcome,cfg.rules);
    }
    expect_value(int(s.result)==result && in.eof(),"incomplete replay");
  }
};

int run(int argc,char** argv) {
  expect_value(argc==3,"games and model");
  const Panel panel; panel.print();
  const int n=std::stoi(argv[1]);
  const Forest forest(argv[2]);
  Audit all;
  std::deque<std::future<Audit>> active;
  auto finish=[&] {
    const auto g=active.front().get(); active.pop_front();
    for (int v=0;v<2;++v) for (int j=0;j<columns;++j) all.scores[v][j].merge(g.scores[v][j]);
  };
  for (int i=0;i<n;++i) if (i%10>=8) {
    active.push_back(std::async(std::launch::async,[&,i] {
      Audit game; game.replay(panel,i,forest); return game;
    }));
    if (int(active.size())==panel.params.at("workers").integer()) finish();
  }
  while (!active.empty()) finish();
  for (int j=0;j<columns;++j) {
    std::cout<<"{\"event\":"<<j<<",\"temperature\":"<<(j<2 ? 0. : settings[j-2])<<",\"conditional\":"<<(j<2 ? 0. : pooling[j-2])<<",\"all\":";
    all.scores[0][j].print(); std::cout<<",\"attacks\":"; all.scores[1][j].print();
    std::cout<<"}"<<std::endl;
  }
  return 0;
}
}
int main(int argc,char** argv) {
  try { return hv::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
