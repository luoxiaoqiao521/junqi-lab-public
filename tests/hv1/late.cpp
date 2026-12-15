// Test-only referee. Reconstruct two legal worlds all the way from the
// opening, keeping the observed prefix and each public settlement fixed.
#include "panel.h"
#include "isolation.h"
#include <future>
#include <deque>

namespace hv {
struct Witness {
  int roots=0,enemy=0,partner=0,public_flag=0,reachable=0,plies=0,contacts=0;
  void add(const Witness& z) {
    roots+=z.roots; enemy+=z.enemy; partner+=z.partner; public_flag+=z.public_flag;
    reachable+=z.reachable; plies+=z.plies; contacts+=z.contacts;
  }
  void print() const {
    std::cout<<"{\"event\":0,\"roots\":"<<roots<<",\"enemy\":"<<enemy<<",\"partner\":"<<partner
      <<",\"revealed\":"<<public_flag<<",\"reachable\":"<<reachable<<",\"prefix_plies\":"<<plies
      <<",\"contacts\":"<<contacts<<"}"<<std::endl;
  }

  // The swapped world must reproduce the viewer's observations and outcomes.
  template<class Vis,class R>
  static bool replays(State& q,const v5::Deal& changed,const State& s,int a,int b,int viewer,Vis vis,
                      const std::vector<Move>& moves,int length,const std::vector<Observation>& views,
                      const std::vector<Outcome>& seen,const R& rules) {
    init_state(q,changed.ranks,changed.first,rules);
    if (!same_observation(observe(q,viewer,vis),views[0])) return false;
    for (int i=0;i<length;++i) {
      if (q.result!=Result::Ongoing || !is_legal(q,moves[i])) return false;
      const auto e=step(q,moves[i],rules);
      if (e.outcome!=seen[i] || !same_observation(observe(q,viewer,vis),views[i+1])) return false;
    }
    return !(q.result!=s.result || q.rank_at[a]==s.rank_at[a] || q.rank_at[b]==s.rank_at[b]);
  }
  // Swap one enemy pair, then (four-dark) one partner pair; prefer reachable targets.
  template<class F>
  void intervene(const State& s,const Observation& v,const bool* target,int viewer,bool dark,F& replace) {
    for (int partner_case=0;partner_case<=int(dark);++partner_case) {
      bool done=false;
      for (int priority=1;priority>=0 && !done;--priority) for (int a=0;a<kNodes && !done;++a) {
        const int seat=s.seat_at[a];
        if (seat<0 || seat==viewer || (seat==(viewer^2))!=bool(partner_case) ||
            target[a]!=bool(priority) || v.rank_at(a)!=Unknown) continue;
        for (int b=0;b<kNodes;++b) {
          if (s.seat_at[b]!=seat || v.rank_at(b)!=Unknown || s.rank_at[a]==s.rank_at[b]) continue;
          if (!replace(a,b)) continue;
          if (partner_case) ++partner; else ++enemy;
          reachable+=priority; done=true; break;
        }
      }
    }
  }

  void test(const v5::Deal& d,const std::vector<Move>& moves,int length,const Policy& p) {
    const auto& rules=p.cfg.rules;
    const auto vis=mode(p.dark);
    State s;
    init_state(s,d.ranks,d.first,rules);
    for (int i=0;i<length;++i) step(s,moves[i],rules);
    expect_value(s.result==Result::Ongoing,"terminal test prefix");
    const int viewer=s.to_move;
    const auto v=observe(s,viewer,vis);
    bool target[kNodes]{};
    std::vector<Move> options;
    gen_moves(v,viewer,options);
    for (Move m:options) target[m.to]=true;

    std::vector<Observation> views;
    std::vector<Outcome> seen;
    int hits=0;
    State start;
    init_state(start,d.ranks,d.first,rules);
    views.push_back(observe(start,viewer,vis));
    Seat original(views.back(),p.dark);
    for (int i=0;i<length;++i) {
      const auto e=step(start,moves[i],rules);
      hits+=e.outcome!=Outcome::Move;
      seen.push_back(e.outcome);
      views.push_back(observe(start,viewer,vis));
      original.advance(views.back(),e.move,e.outcome,p);
    }
    std::optional<do1::Choice> expected;
    const auto replace=[&](int a,int b) {
      const int owner=s.seat_at[a];
      auto changed=d;
      const int j=s.id_at[a]%kPiecesPerSeat,k=s.id_at[b]%kPiecesPerSeat;
      expect_value(s.rank_at[a]==d.ranks[owner][j] && s.rank_at[b]==d.ranks[owner][k],"slot drift");
      std::swap(changed.ranks[owner][j],changed.ranks[owner][k]);
      if (!valid_layout(changed.ranks[owner])) return false;
      State q;
      if (!replays(q,changed,s,a,b,viewer,vis,moves,length,views,seen,rules)) return false;
      // Independently filter and feed the intervened world. Do not reuse
      // the old listener, the old observations or a cached move.
      init_state(q,changed.ranks,d.first,rules);
      Seat other(observe(q,viewer,vis),p.dark);
      for (int i=0;i<length;++i) {
        const auto e=step(q,moves[i],rules);
        other.advance(observe(q,viewer,vis),e.move,e.outcome,p);
      }
      if (!expected) expected=original.choose(p);
      const auto x=other.choose(p);
      expect_value(identical(x,*expected) && is_legal(q,x.move) && is_legal(s,x.move),
                   "late observation isolation");
      return true;
    };
    intervene(s,v,target,viewer,p.dark,replace);
    if (expected) {
      ++roots; public_flag+=v.revealed_flags!=0; contacts+=hits; plies+=length;
    }
  }
  void check_game(const Panel& panel,int i,const Policy& p) {
    const auto d=panel.deal(0,i);
    std::ifstream in("data/derived/hv1/train-"+std::to_string(i)+".bin",std::ios::binary);
    int result=0;
    in.read(reinterpret_cast<char*>(&result),sizeof(result));
    expect_value(bool(in) && result>0 && i%2==int(p.dark),"completed fold");
    State s;
    init_state(s,d.ranks,d.first,p.cfg.rules);
    std::vector<Move> moves;
    int reveal=0;
    for (Move m;in.read(reinterpret_cast<char*>(&m),sizeof(m));) {
      expect_value(s.result==Result::Ongoing && is_legal(s,m),"replay mismatch");
      const auto e=step(s,m,p.cfg.rules);
      if (!reveal && e.revealed_mask) reveal=s.ply;
      moves.push_back(m);
    }
    expect_value(in.eof() && !in.gcount() && result==int(s.result),"invalid record");
    const int length=int(moves.size()),early=std::min(44,length/2);
    const int late=std::max({reveal+2,length*2/3,early+1});
    if (early>=8) test(d,moves,early,p);
    if (late<length) test(d,moves,late,p);
  }
};

int run(int argc,char** argv) {
  expect_value(argc==6,"mode variant scale weights training games");
  const Panel panel; panel.print();
  const bool dark=bool(std::stoi(argv[1]));
  const auto prior=panel.model(dark);
  const Forest forest(argv[4]);
  const Policy p{panel.cfg,prior,forest,dark,argv[2],.01*std::stoi(argv[3])};
  const int n=std::stoi(argv[5]);
  expect_value(n>=20 && n<=1000,"invalid fold");
  std::deque<std::future<Witness>> active;
  Witness all;
  auto finish=[&] { all.add(active.front().get()); active.pop_front(); };
  for (int i=8+int(dark);i<n;i+=10) {
    active.push_back(std::async(std::launch::async,[&,i] {
      Witness w;
      w.check_game(panel,i,p);
      return w;
    }));
    if (int(active.size())==panel.params.at("workers").integer()) finish();
  }
  while (!active.empty()) finish();
  all.print();
  expect_value(all.enemy>=n/10 && (!dark || all.partner>=n/10) && all.public_flag &&
               all.reachable && all.contacts,"insufficient counterfactual coverage");
  return 0;
}
}
int main(int argc,char** argv) {
  try { return hv::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
