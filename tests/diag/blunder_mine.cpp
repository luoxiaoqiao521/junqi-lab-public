// Compare a frozen recorded decision to a deeper judge and a candidate at
// exactly the same observed root. Only the referee labels tactical features.
#include "diagnosis.h"
#include "probe.h"

namespace diag {
struct Settings {
  Options judge,candidate;
  int stride,extra;
  Settings(Arguments& args,const Options& frozen) : judge(frozen),candidate(frozen) {
    stride=args.number("--stride",1,1,1000000);
    extra=args.number("--candidate-ext",0,0,4);
    judge.depth=args.number("--judge-depth",10,2,16);
    judge.width=args.number("--judge-width",3,1,32);
    judge.cap=args.number("--judge-cap",8000,1,65536);
    candidate.depth=args.number("--candidate-depth",candidate.depth,2,16);
    candidate.width=args.number("--candidate-width",candidate.width,1,32);
    candidate.cap=args.number("--candidate-cap",candidate.cap,1,65536);
    args.finish();
  }
};

inline bool approaches(Move move,int seat) {
  const auto& m=v5::detail::move_dist().piece;
  const auto near_hq=[&](int n){ return std::min(m[n][bd1::hq(seat,0)],m[n][bd1::hq(seat,1)])<=2; };
  return near_hq(move.to) && !near_hq(move.from);
}

inline int adjacent(const State& state,int seat) {
  int count=0;
  for (int j=0;j<2;++j) for (int n:Board::get().road(bd1::hq(seat,j))) {
    const int owner=state.seat_at[n];
    count+=owner>=0 && owner<kSeats && team_of(owner)!=team_of(seat);
  }
  return count;
}

struct Decision {
  bool same,eligible,candidate_judge,candidate_played;
  double loss;
  std::array<int,9> features{};
};

inline std::array<int,9> features(const State& s,Move played,Move best) {
  const int seat=s.to_move;
  int judge_hq=0,played_hq=0,reach=0,live=0;
  for (int e=team_of(seat)^1;e<kSeats;e+=2) {
    reach+=adjacent(s,e);
    for (int j=0;j<2;++j) {
      judge_hq+=best.to==bd1::hq(e,j);
      played_hq+=played.to==bd1::hq(e,j);
    }
  }
  for (int owner:s.seat_at) live+=owner>=0 && owner<kSeats;
  return {s.seat_at[played.to]>=0,s.seat_at[best.to]>=0,approaches(played,seat),approaches(best,seat),
          judge_hq,played_hq,adjacent(s,seat),reach,live};
}

inline Decision assess(const Seat& seat,const hv2::FrozenParts& fp,const Settings& cfg,Move played,
                       const State& referee) {
  const int v=seat.history.view.viewer;
  const auto root=fp.root(seat.history,seat.trace);
  Probe judge{{fp.policy.cfg,cfg.judge,v,team_of(v),fp.dark}};
  const auto verdict=judge.measure(root,played);
  Probe candidate{{fp.policy.cfg,cfg.candidate,v,team_of(v),fp.dark}};
  const Move test=cfg.extra ? candidate.measure(root,played,cfg.extra).best : candidate.choose(root).move;
  const bool same=verdict.best==played;
  const bool eligible=same || verdict.played_depth==verdict.depth;
  const double loss=eligible && !same ? verdict.score-verdict.played_score : 0.;
  expect_value(loss>=0 && std::isfinite(loss) && is_legal(referee,test) && is_legal(referee,verdict.best),
               "invalid judge or candidate");
  Decision d{same,eligible,test==verdict.best,test==played,loss};
  if (loss>3) d.features=features(referee,played,verdict.best);
  return d;
}

inline std::vector<Decision> mine(const Panel& panel,const hv2::FrozenParts& fp,const Settings& cfg,
                                  const hv2::Record& r) {
  auto state=deal(panel,r.index);
  std::vector<Seat> seats;
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(state,j,mode(fp.dark)),fp.dark);
  std::vector<Decision> decisions;
  for (const auto move:r.moves) {
    expect_value(is_legal(state,move),"illegal replay move");
    if (state.ply%cfg.stride==0)
      decisions.push_back(assess(seats[state.to_move],fp,cfg,move,state));
    const auto e=step(state,move,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(state,j,mode(fp.dark)),e.move,e.outcome,fp.policy);
  }
  complete(state,r);
  return decisions;
}

struct Errors {
  int decisions=0,same=0,eligible=0,candidate_judge=0,candidate_played=0,big=0,fixed=0,unchanged=0;
  double loss=0,big_loss=0;
  std::array<int,9> big_features{};
  void add(const Decision& d) {
    ++decisions;
    same+=d.same;
    eligible+=d.eligible;
    candidate_judge+=d.candidate_judge;
    candidate_played+=d.candidate_played;
    loss+=d.loss;
    if (d.loss<=3) return;
    ++big;
    big_loss+=d.loss;
    fixed+=d.candidate_judge;
    unchanged+=d.candidate_played;
    for (size_t i=0;i<big_features.size();++i) big_features[i]+=d.features[i];
  }
  void print(const Settings& cfg) const {
    std::cout<<std::setprecision(17)<<",\"stride\":"<<cfg.stride<<",\"judge\":["
             <<cfg.judge.cap<<','<<cfg.judge.depth<<','<<cfg.judge.width<<"],\"candidate\":["
             <<cfg.candidate.cap<<','<<cfg.candidate.depth<<','<<cfg.candidate.width<<','<<cfg.extra
             <<"],\"decisions\":"<<decisions<<",\"same\":"<<same<<",\"eligible\":"<<eligible
             <<",\"unequal_depth\":"<<decisions-eligible<<",\"loss\":"<<loss<<",\"big_loss\":"<<big_loss
             <<",\"candidate_judge\":"<<candidate_judge<<",\"candidate_played\":"<<candidate_played
             <<",\"big\":"<<big<<",\"fixed\":"<<fixed<<",\"unchanged\":"<<unchanged<<",\"big_features\":";
    array(big_features);
    std::cout<<"}\n";
  }
};

void run(Arguments& args) {
  const Range range(args);
  const auto dir=args.take("--dir","h1");
  const Panel panel;
  const hv2::FrozenParts fp(panel,range.dark);
  const Settings cfg(args,fp.policy.options);
  Errors totals;
  ordered(range.end-range.begin,range.workers,[&](int i) {
    return mine(panel,fp,cfg,record(dir,range.dark,range.begin+i));
  },[&](const auto& game){ for (const auto& d:game) totals.add(d); });
  header("judge",range,panel);
  totals.print(cfg);
}
} // namespace diag

int main(int argc,char** argv) { return diag::execute(argc,argv,diag::run); }
