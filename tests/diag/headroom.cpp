// Development-only referee experiment. Never link the intervention into a player.
#include "reveal.h"
#include "../hv1/frozen.h"

namespace diag {
struct Match {
  int units=0,plies=0,restored=0,truncated=0;
  std::array<long long,2> nodes{},moves{};
};

struct Experiment {
  const Panel& panel;
  const hv2::FrozenParts& fp;
  const Bundle& champion;
  const Ladder& cfg;
  const std::optional<hv3::Belief3>& belief;

  do1::Choice diagnose(const Seat& seat,const State& state,Match& match) const {
    const auto& h=seat.history;
    const int v=h.view.viewer;
    expect_value(v==h.view.turn && v==state.to_move && seat.dark==fp.dark,"incorrect diagnostic seat");
    auto root=fp.root(h,seat.trace);
    if (belief) {
      const auto prior=fp.dark ? do2::predict(h,fp.prior) : fp.prior.predict(h);
      belief->apply(root,h,seat.trace,prior,fp.dark);
    }
    match.restored+=reveal(root,state,h,cfg);
    Search search{fp.policy.cfg,fp.policy.options,v,team_of(v),fp.dark};
    return search.choose(root);
  }

  Match play(int index,int swap) const {
    Match match;
    auto state=deal(panel,index);
    std::vector<Seat> listeners;
    std::vector<Player> controls;
    for (int j=0;j<kSeats;++j) {
      const auto v=observe(state,j,mode(fp.dark));
      listeners.emplace_back(v,fp.dark);
      controls.emplace_back(champion,v);
    }
    while (state.result==Result::Ongoing) {
      const int actor=state.to_move,side=team_of(actor)==swap ? 0 : 1;
      const auto choice=side==0 ? diagnose(listeners[actor],state,match) : controls[actor].choose();
      match.nodes[side]+=choice.nodes;
      ++match.moves[side];
      expect_value(is_legal(state,choice.move),"illegal diagnostic move");
      const auto e=step(state,choice.move,panel.cfg.rules);
      for (int j=0;j<kSeats;++j) {
        const auto v=observe(state,j,mode(fp.dark));
        if (team_of(j)==swap) listeners[j].advance(v,e.move,e.outcome,fp.policy);
        else controls[j].advance(v,e.move,e.outcome);
      }
    }
    match.plies=state.ply;
    match.truncated=state.result==Result::Truncated;
    const bool decided=state.result==Result::Team0Wins || state.result==Result::Team1Wins;
    match.units=decided ? 2*int((state.result==Result::Team0Wins)==(swap==0)) : 1;
    return match;
  }
};

struct Summary {
  int games=0,plies=0,restored=0,truncated=0;
  std::array<int,3> wdl{};
  std::array<long long,2> nodes{},moves{};
  void add(const Match& g) {
    ++games;
    if (!g.truncated) ++wdl[2-g.units];
    plies+=g.plies;
    restored+=g.restored;
    truncated+=g.truncated;
    for (int i=0;i<2;++i) {
      nodes[i]+=g.nodes[i];
      moves[i]+=g.moves[i];
    }
  }
  void print(const Ladder& cfg,bool hv3) const {
    std::cout<<std::setprecision(17)<<",\"mode\":\""<<cfg.name<<"\",\"alpha\":"<<cfg.alpha
             <<",\"wrong\":"<<cfg.wrong<<",\"rate\":"<<cfg.rate<<",\"hv3\":"<<hv3
             <<",\"games\":"<<games<<",\"plies\":"<<plies<<",\"restored_seats\":"<<restored
             <<",\"truncated\":"<<truncated<<",\"score\":"<<(wdl[0]+.5*(wdl[1]+truncated))/games<<",\"w_d_l\":";
    array(wdl);
    std::cout<<",\"nodes\":"; array(nodes);
    std::cout<<",\"moves\":"; array(moves);
    std::cout<<"}\n";
  }
};

void run(Arguments& args) {
  const Range range(args);
  const Ladder cfg(args);
  const auto model=args.take("--model","");
  args.finish();
  const Panel panel;
  const hv2::FrozenParts fp(panel,range.dark);
  const Bundle champion(range.dark);
  std::optional<hv3::Belief3> belief;
  if (!model.empty()) belief.emplace(model,0.);
  const Experiment experiment{panel,fp,champion,cfg,belief};
  Summary totals;
  ordered(2*(range.end-range.begin),range.workers,[&](int i) {
    return experiment.play(range.begin+i/2,i%2);
  },[&](const Match& g){ totals.add(g); });
  header("headroom",range,panel);
  totals.print(cfg,belief.has_value());
}
} // namespace diag

int main(int argc,char** argv) { return diag::execute(argc,argv,diag::run); }
