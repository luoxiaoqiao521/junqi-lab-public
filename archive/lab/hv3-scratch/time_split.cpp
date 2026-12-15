// Diagnosis: per-decision time split between building the root belief and the search (single thread).
// Usage: time_split <dir> <dark> <begin> <end>
#include "player.h"
#include "record.h"
#include <filesystem>

namespace hv2 {
int run(int argc,char** argv) {
  expect_value(argc==5,"dir dark begin end");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  double t_pred=0,t_refine=0,t_search=0,t_trace=0;
  long long n=0,nodes=0,laws=0;
  for (int i=std::stoi(argv[3]);i<std::stoi(argv[4]);++i) {
    const auto file=Record::path(argv[1],dark,i);
    if (!std::filesystem::exists(file)) continue;
    const auto r=Record::load(file);
    const auto d=panel.deal(r.split,r.index);
    State s;
    init_state(s,d.ranks,d.first,panel.cfg.rules);
    std::vector<Seat> seats;
    for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(dark)),dark);
    for (const Move m:r.moves) {
      if (s.result!=Result::Ongoing) break;
      const int v=s.to_move;
      const auto& h=seats[v].history;
      auto a=Clock::now();
      auto root=dark ? do2::predict(h,fp.prior) : fp.prior.predict(h);
      t_pred+=hv::ms(a); a=Clock::now();
      refine(root,h,seats[v].trace,fp.weights,dark,fp.policy.shrink);
      t_refine+=hv::ms(a); a=Clock::now();
      Search sr{fp.policy.cfg,fp.policy.options,v,team_of(v),dark};
      prof().seen.clear();
      const auto x=sr.choose(root);
      t_search+=hv::ms(a); nodes+=x.nodes; laws+=sr.laws; ++n;
      const auto e=step(s,m,panel.cfg.rules);
      a=Clock::now();
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(dark)),e.move,e.outcome,fp.policy);
      t_trace+=hv::ms(a);
    }
  }
  std::cout<<"{\"decisions\":"<<n<<",\"ms_predict\":"<<t_pred/n<<",\"ms_refine\":"<<t_refine/n<<",\"ms_search\":"<<t_search/n
           <<",\"ms_trace_update_4_seats\":"<<t_trace/n<<",\"nodes\":"<<double(nodes)/n<<",\"laws\":"<<double(laws)/n<<",\"us_law\":"<<prof().law/n<<",\"us_prices\":"<<prof().prices/n<<",\"us_eval\":"<<prof().eval/n<<",\"us_contacts\":"<<prof().contacts/n<<",\"n_law\":"<<double(prof().n_law)/n<<",\"n_eval\":"<<double(prof().n_eval)/n<<",\"n_contacts\":"<<double(prof().n_contacts)/n<<",\"law_repeat_share\":"<<double(prof().n_law_repeat)/std::max(1LL,prof().n_law)<<"}"<<std::endl;
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
