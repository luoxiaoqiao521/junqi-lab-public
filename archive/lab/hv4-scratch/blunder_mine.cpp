// Diagnosis: score each decision of recorded HV1 games with a deeper judge search (same belief), for
// the judge's best move and the move actually played. Aggregates only.
// Usage: blunder_mine <dir> <dark> <begin> <end> <stride> <workers>
#include "netorder.h"
#include "record.h"
#include <filesystem>
#include <deque>
#include <future>

namespace hv2 {
struct Row9 { int ply,capture_hv1,capture_judge,near_own_hq_judge,near_own_hq_hv1,same,depth,final_depth; double loss;
  double best,played; int judge_hq,hv1_hq,rank_judge,rank_hv1,own_threat,enemy_reach,pieces; int cand_is_judge,cand_is_played; double cand_loss; int cand_same_depth; };

// Is node n an HQ of an enemy seat of `team`?
inline bool enemy_hq(int n,int team) {
  for (int e=team^1;e<kSeats;e+=2) if (n==bd1::hq(e,0) || n==bd1::hq(e,1)) return true;
  return false;
}

inline int hq_dist(int n,int seat) {
  const auto& m=v5::detail::move_dist().piece;
  return std::min(int(m[n][bd1::hq(seat,0)]),int(m[n][bd1::hq(seat,1)]));
}

inline int own_threat(const State& s,int v) {  // enemy pieces one road step from our seat's HQs
  int c=0;
  for (int j=0;j<2;++j) for (int from:Board::get().road(bd1::hq(v,j))) {
    const int a=s.seat_at[from];
    c+=a>=0 && a<kSeats && team_of(a)!=team_of(v);
  }
  return c;
}
inline int enemy_reach(const State& s,int v) {  // our team's pieces one road step from an enemy HQ
  int c=0;
  for (int e=team_of(v)^1;e<kSeats;e+=2) for (int j=0;j<2;++j) for (int from:Board::get().road(bd1::hq(e,j))) {
    const int a=s.seat_at[from];
    c+=a>=0 && a<kSeats && team_of(a)==team_of(v);
  }
  return c;
}
inline int pieces(const State& s) { int c=0; for (int n=0;n<kNodes;++n) c+=s.seat_at[n]>=0 && s.seat_at[n]<kSeats; return c; }

inline std::vector<Row9> mine_game(const Panel& panel,const FrozenParts& fp,const Options& judge,const Record& r,int stride) {
  const auto d=panel.deal(r.split,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(fp.dark)),fp.dark);
  std::vector<Row9> out;
  for (size_t t=0;t<r.moves.size() && s.result==Result::Ongoing;++t) {
    const Move played=r.moves[t];
    if (t%stride==0) {
      const int v=s.to_move;
      auto root=fp.root(seats[v].history,seats[v].trace);
      if (const auto* b=hv3_belief()) {  // four-dark: the champion's beliefs, as the network was trained on
        const auto prior=fp.dark ? do2::predict(seats[v].history,fp.prior) : fp.prior.predict(seats[v].history);
        b->apply(root,seats[v].history,seats[v].trace,prior,fp.dark);
      }
      // Candidate under test (env CAND_*), at HV1's own budget: does it pick the judge's move?
      static const Options cand_opt=[&] {
        Options o=fp.policy.options;
#pragma warning(suppress:4996)
        if (const char* x=std::getenv("CAND_CAP")) o.cap=std::atoi(x);
#pragma warning(suppress:4996)
        if (const char* x=std::getenv("CAND_DEPTH")) o.depth=std::atoi(x);
#pragma warning(suppress:4996)
        if (const char* x=std::getenv("CAND_WIDTH")) o.width=std::atoi(x);
        return o;
      }();
      Search c{fp.policy.cfg,cand_opt,v,team_of(v),fp.dark};
#pragma warning(suppress:4996)
      if (const char* x=std::getenv("CAND_EXT")) c.threat_ext=std::atoi(x);
#pragma warning(suppress:4996)
      static const char* net_file=std::getenv("CAND_NET");
      static const std::unique_ptr<ExNet2> net=net_file ? std::make_unique<ExNet2>(net_file) : nullptr;
      std::unique_ptr<NetOrder> order;
      if (net) { order=std::make_unique<NetOrder>(*net,fp.policy.cfg.rules,root,seats[v].history,seats[v].trace); c.net_rank=order.get(); }
      const auto cand=c.choose(root);
      Search a{fp.policy.cfg,judge,v,team_of(v),fp.dark};
      a.watch=&played;
      a.record_roots=true;
      const auto best=a.choose(root);
      double cand_score=0; int cand_depth=0;
      for (const auto& rs:a.roots_out) if (rs.move==cand.move) { cand_score=rs.score; cand_depth=rs.depth; }
      const auto enemy_at=[&](int n) { return s.seat_at[n]>=0 && s.seat_at[n]<kSeats && team_of(s.seat_at[n])!=team_of(v); };
      out.push_back({int(t),enemy_at(played.to),enemy_at(best.move.to),
                     hq_dist(best.move.to,v)<=2 && hq_dist(best.move.from,v)>2,hq_dist(played.to,v)<=2 && hq_dist(played.from,v)>2,
                     best.move==played,a.watched_depth,best.depth,best.value-a.watched_score,
                     best.value,a.watched_score,enemy_hq(best.move.to,team_of(v)),enemy_hq(played.to,team_of(v)),
                     int(s.rank_at[best.move.from]),int(s.rank_at[played.from]),own_threat(s,v),enemy_reach(s,v),pieces(s),
                     cand.move==best.move,cand.move==played,best.value-cand_score,cand.move==best.move || cand_depth==best.depth});
    }
    const auto e=step(s,played,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(fp.dark)),e.move,e.outcome,fp.policy);
  }
  return out;
}

int run(int argc,char** argv) {
  expect_value(argc==7,"dir dark begin end stride workers");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  Options judge=fp.policy.options;
  judge.cap=8000; judge.depth=10; judge.width=3;
  const int begin=std::stoi(argv[3]),end=std::stoi(argv[4]),stride=std::stoi(argv[5]),workers=std::stoi(argv[6]);
  std::deque<std::future<std::vector<Row9>>> active;
  int next=begin;
  while (true) {
    while (int(active.size())<workers && next<end) {
      const auto file=Record::path(argv[1],dark,next++);
      if (!std::filesystem::exists(file)) continue;
      active.push_back(std::async(std::launch::async,[&,file] { return mine_game(panel,fp,judge,Record::load(file),stride); }));
    }
    if (active.empty()) break;
    for (const auto& x:active.front().get())
      std::cout<<x.ply<<' '<<x.capture_hv1<<' '<<x.capture_judge<<' '<<x.near_own_hq_hv1<<' '<<x.near_own_hq_judge<<' '<<x.same<<' '<<x.depth<<' '<<x.final_depth<<' '<<x.loss<<' '<<x.best<<' '<<x.played<<' '<<x.judge_hq<<' '<<x.hv1_hq<<' '<<x.rank_judge<<' '<<x.rank_hv1<<' '<<x.own_threat<<' '<<x.enemy_reach<<' '<<x.pieces<<' '<<x.cand_is_judge<<' '<<x.cand_is_played<<' '<<x.cand_loss<<' '<<x.cand_same_depth<<'\n';
    active.pop_front();
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
