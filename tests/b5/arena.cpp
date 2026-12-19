// B5-0 arena. Referee only: aggregate outcomes, timings, work and the library row ids that were dealt
// or chosen (row ids, never ranks). The player is HV5 exactly as tests/b7/fie/term.cpp binds it
// (a01vote root belief, HV2 four-dark leaf k 30.22, compile-time cap B7_SEARCH_CAP=1496).
// Candidate = HV5 whose two seats play layouts drawn from the B5 chosen list (tests/b5/chooser.py,
// split-0 R1-R4 top 10%); opponent = HV5 (screens, confirmation) or HV3 (anchor) on the library deal.
// The chooser input is (split, pair) only: no observation and no other seat's layout enters it.
#include "../b7/fie/native_model.h"
#include "../hv2/search.h"

#ifndef B7_SEARCH_CAP
#error "the HV5 cap is a compile argument"
#endif

namespace b7 {
// Identical to tests/b7/fie/term.cpp WithTerm (the frozen HV5 binding).
struct WithTerm : Candidate {
  hv::Options options;
  hv2::Value term{"v1-1-gbdt",.01*3022};
  WithTerm(const FrozenParts& p,const Belief3& c,const Native& n)
    : Candidate{p,c,n},options(p.policy.options) {
    expect_value(p.dark && options.cap==1930 && options.depth==8 && options.width==2 &&
                 options.roots==18 && p.policy.cfg.nodes==65536,"full search profile");
    static_assert(B7_SEARCH_CAP>=100 && B7_SEARCH_CAP<5000);
    options.cap=B7_SEARCH_CAP;
    expect_value(term.type==1 && term.fingerprint==4661974933284045632ull,"not the HV2 four-dark value");
  }
  do1::Choice choose(const View& v) const {
    Position p;
    root(v,p);
    int s=v.history.view.viewer;
    expect_value(s==v.history.view.turn,"personal decision required");
    hv2::Search search{fp.policy.cfg,options,s,team_of(s),true,&term};
    return search.choose(p);
  }
};
} // namespace b7

#define Candidate WithTerm
#include "../b7/fie/arena_checks.h"
#undef Candidate

namespace b7 {
constexpr uint64_t ChooserSeed=0xB5000001ull;
constexpr int ChosenCount=89;
constexpr uint64_t ChosenHash=12713175468586884660ull;  // fnv1a of build/b5/chosen.txt ints (sha256 6afcd285...).

struct Chooser {
  std::vector<int> list;
  Chooser(const Panel& panel,const std::string& file) {
    std::ifstream in(file);
    for (int x;in>>x;) list.push_back(x);
    expect_value(in.eof() && int(list.size())==ChosenCount,"chosen list size");
    const auto h=fnv1a(list.data(),list.size()*sizeof(int));
    if (h!=ChosenHash) { std::cerr<<"chosen hash "<<h<<std::endl; throw std::runtime_error("chosen list hash"); }
    const auto& pool=panel.pools[0];
    for (int i:list) {
      expect_value(std::find(pool.begin(),pool.end(),i)!=pool.end(),"chosen layout outside split 0");
      int8_t row[kPiecesPerSeat];
      std::copy(panel.rows[i].begin(),panel.rows[i].end(),row);
      expect_value(valid_layout(row),"chosen layout rejected by the rules core");
    }
  }
  // Two distinct rows for the candidate team. Depends on (split, pair) and the fixed seed only.
  std::array<int,2> pick(int split,int pair) const {
    Rng rng(mix_seed(ChooserSeed,uint64_t(split)*1000003ull+uint64_t(pair)));
    const auto n=uint32_t(list.size());
    const int a=list[rng.below(n)];
    int b;
    do { b=list[rng.below(n)]; } while (b==a);
    return {a,b};
  }
};

struct Played {
  int result=0,units=0,plies=0,first_out=-1,first_ply=-1;
  std::array<int,4> ids{};
  Side a,b;
  double path_a=0,path_b=0;
  void emit(int split,int id,int swap,const std::string& mode,const std::string& opp) const {
    std::cout<<std::setprecision(12)<<"{\"split\":"<<split<<",\"pair\":"<<id<<",\"swap\":"<<swap
      <<",\"mode\":\""<<mode<<"\",\"opponent\":\""<<opp<<"\",\"result\":"<<result<<",\"units\":"<<units
      <<",\"plies\":"<<plies<<",\"first_out_a\":"<<first_out<<",\"first_out_ply\":"<<first_ply
      <<",\"rows\":["<<ids[0]<<','<<ids[1]<<','<<ids[2]<<','<<ids[3]<<"],\"fallbacks\":0,\"trace_ms\":["
      <<path_a<<','<<path_b<<"],\"a\":";
    a.emit(); std::cout<<",\"b\":"; b.emit(); std::cout<<"}\n";
  }
};

struct Match {
  const Panel& panel;
  const WithTerm& a;
  const WithTerm& five;
  const hv3::Hv3& three;
  const Chooser* chooser;  // null = library layouts for the candidate too (reproduction only)
  int split;
  bool hv3_opponent;
  Played play(int index,int swap) const {
    const auto d=panel.deal(split,index);
    const auto& rules=panel.cfg.rules;
    int8_t ranks[kSeats][kPiecesPerSeat];
    Played g;
    for (int s=0;s<kSeats;++s) {
      std::copy(d.ranks[s],d.ranks[s]+kPiecesPerSeat,ranks[s]);
      g.ids[s]=d.indices[s];
    }
    const auto ours=[&](int actor) {return team_of(actor)==swap;};
    if (chooser) {
      const auto c=chooser->pick(split,index);
      int k=0;
      for (int s=0;s<kSeats;++s) if (ours(s)) {
        const auto& row=panel.rows[c[k]];
        std::copy(row.begin(),row.end(),ranks[s]);
        g.ids[s]=c[k++];
        expect_value(valid_layout(ranks[s]),"chosen layout rejected");
      }
      expect_value(k==2,"candidate seats");
    }
    State s;
    init_state(s,ranks,d.first,rules);
    for (int v=0;v<kSeats;++v)
      expect_value(std::equal(ranks[v],ranks[v]+kPiecesPerSeat,s.rank_of+v*kPiecesPerSeat),"deployment not applied");
    std::vector<View> seats;
    seats.reserve(4);
    for (int v=0;v<kSeats;++v) seats.emplace_back(observe(s,v,mode(true)));
    while (s.result==Result::Ongoing) {
      const int v=s.to_move;
      const auto m=ours(v) ? g.a.play([&]{return a.choose(seats[v]);}) :
        g.b.play([&]{return hv3_opponent ? three.choose(seats[v]) : five.choose(seats[v]);});
      expect_value(is_legal(s,m),"illegal match move");
      const auto e=step(s,m,rules);
      for (int j=0;j<kSeats;++j) {
        const auto o=observe(s,j,mode(true));
        const bool path=ours(j) || !hv3_opponent;
        seats[j].Seat::advance(o,m,e.outcome,a.fp.policy);
        if (path) {
          const auto t=Clock::now();
          seats[j].path.advance(o,m,e.outcome);
          (ours(j) ? g.path_a : g.path_b)+=hv::ms(t);
        }
        if (g.first_ply<0 && (e.eliminated_mask & (1<<j))) {
          g.first_ply=s.ply;
          g.first_out=int(ours(j));
        }
      }
    }
    g.result=int(s.result); g.plies=s.ply;
    const bool won=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
    g.units=won ? 2*int((s.result==Result::Team0Wins)==(swap==0)) : 1;
    expect_value(g.a.moves+g.b.moves==g.plies && g.result>0 && !fallbacks,"incomplete game");
    return g;
  }
};

// Registered before any game (ops/deals.json B5-0 allocation; 5000+16 pairs = used HV5 confirm deals,
// replayed only to prove this binary reproduces frozen HV5 move for move; not a comparison).
inline bool registered(const std::string& mode,const std::string& opp,int split,int start,int pairs) {
  if (mode=="library") return opp=="hv3" && split==2 && start==5000 && pairs==16;
  if (mode!="chosen") return false;
  if (opp=="hv3") return split==1 && start==15100 && pairs==150;
  if (opp!="hv5") return false;
  if (split==2) return start==8000 && pairs==450;
  return split==1 && pairs==150 && (start==16000 || start==16150 || start==16300);
}

inline void checks(const Panel& panel,const WithTerm& a,const Chooser& chooser) {
  // Player isolation (same harness as the HV5 gate) and chooser determinism / independence.
  const auto s=parallel<int>(48,[&](int i){return swapped(panel,a,i);});
  const auto c=parallel<int>(32,[&](int i){return visible(panel,a,i);});
  const int hits=std::accumulate(s.begin(),s.end(),0),control=std::accumulate(c.begin(),c.end(),0);
  expect_value(hits>0 && control>0,"isolation controls");
  std::set<int> used;
  int repeats=0;
  for (int split=1;split<3;++split) for (int pair=0;pair<20000;++pair) {
    const auto x=chooser.pick(split,pair),y=chooser.pick(split,pair);
    expect_value(x==y && x[0]!=x[1],"chooser repeat");
    used.insert(x[0]); used.insert(x[1]); ++repeats;
  }
  std::cout<<"{\"isolation\":48,\"contacts\":"<<hits<<",\"visible\":32,\"visible_changed\":"<<control
    <<",\"chooser_repeats\":"<<repeats<<",\"chooser_rows_used\":"<<used.size()<<",\"chosen\":"<<chooser.list.size()
    <<",\"fallbacks\":0}"<<std::endl;
}

int entry(int argc,char** argv) {
#ifndef B7_OBSERVE_CATCH
  throw std::runtime_error("require instrumented HV3 build");
#endif
  expect_value(argc>=5,"stage hv3-model net chosen [mode opponent split start pairs]");
  const Panel panel;
  const FrozenParts fp(panel,true);
  const auto& opt=fp.policy.options;
  expect_value(fp.policy.variant=="long_dark" && opt.cap==1930 && opt.depth==8 && opt.width==2 &&
               opt.roots==18 && panel.cfg.nodes==65536 && fp.policy.shrink==1.1,"profile mismatch");
  const Belief3 champ(argv[2],0.);
  const Native net(argv[3]);
  const WithTerm a{fp,champ,net};
  const hv3::Hv3 b{fp,champ};
  const Chooser chooser(panel,argv[4]);
  const std::string stage=argv[1];
  if (stage=="check" && argc==5) { checks(panel,a,chooser); return 0; }
  expect_value(stage=="play" && argc==10,"unknown stage or arguments");
  const std::string mode=argv[5],opp=argv[6];
  const int split=std::stoi(argv[7]),start=std::stoi(argv[8]),pairs=std::stoi(argv[9]);
  expect_value(registered(mode,opp,split,start,pairs),"unregistered comparison");
  const Match match{panel,a,a,b,mode=="chosen" ? &chooser : nullptr,split,opp=="hv3"};
  const auto rows=parallel<Played>(2*pairs,[&](int i){return match.play(start+i/2,i%2);});
  for (int i=0;i<2*pairs;++i) rows[i].emit(split,start+i/2,i%2,mode,opp);
  return 0;
}
} // namespace b7

int main(int argc,char** argv) {
  try { return b7::entry(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
