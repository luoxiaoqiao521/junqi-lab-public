#include "panel.h"
#include "isolation.h"
#include "postgame.h"
#include <atomic>
#include <future>
#include <mutex>

namespace hv {
struct Work {
  int depth2=0,contacts=0,reveals=0,lost=0,retired=0,hot=0;
  int unsupported=0,first_unsupported=-1,unextended=0;
  int64_t nodes=0,forecasts=0,depths[9]{};
  int max_forecasts=0;
  double prefix=0;
  std::vector<int> us;
  void add(const do1::Choice& x,double dt,const Policy& policy) {
    if (policy.variant!="champ" && policy.variant!="belief") {
      if (policy.options.depth>2)
        expect_value(x.hits<=policy.options.cap,"forecast cap overrun");
      forecasts+=x.hits; max_forecasts=std::max(max_forecasts,x.hits);
    }
    us.push_back(int(std::round(dt*1000)));
    expect_value(x.depth>=1 && x.depth<=8,"unsupported search depth");
    nodes+=x.nodes; depth2+=x.depth>=2; ++depths[x.depth]; hot+=dt>500;
  }
  void print() const {
    std::cout<<"{\"n\":"<<us.size()<<",\"depth2\":"<<depth2<<",\"nodes\":"<<nodes
      <<",\"forecasts\":"<<forecasts<<",\"max_forecasts\":"<<max_forecasts
      <<",\"contacts\":"<<contacts<<",\"reveals\":"<<reveals<<",\"lost\":"<<lost
      <<",\"retired\":"<<retired<<",\"over500\":"<<hot<<",\"unsupported\":"<<unsupported
      <<",\"unextended\":"<<unextended<<",\"first_unsupported\":"<<first_unsupported<<",\"prefix_ms\":"<<prefix<<",\"depths\":[";
    for (int i=1;i<=8;++i) std::cout<<(i>1 ? "," : "")<<depths[i];
    std::cout<<"],\"us\":[";
    for (size_t i=0;i<us.size();++i) std::cout<<(i ? "," : "")<<us[i];
    std::cout<<"]}";
  }
};

// Last resort only if the reference also throws in its native one-ply
// recapture extension. Use its full one-ply expectation without recapture.
// All such games count as losses in the pessimistic sensitivity analysis.
do1::Choice unextended_reference(const History& h,const Policy& p) {
  expect_value(p.variant=="champ","no substitute for a failed candidate");
  const auto root=p.dark ? do2::predict(h,p.prior) : p.prior.predict(h);
  const int team=team_of(h.view.viewer);
  do1::Choice best{};
  best.value=-1e12;
  for (const auto& a:do1::actions(root,false,p.cfg)) {
    double z=0,value=0;
    for (const auto& b:do1::contacts(root,a,p.cfg.rules))
      do2::expand(root,a.move,b,p.cfg.rules,[&](const Position& child,double weight) {
        z+=weight; ++best.nodes;
        value+=weight*do1::evaluate(child,team,p.cfg,false);
      });
    expect_value(std::abs(z-1)<1e-7,"reference one-ply mass");
    if (value>best.value) { best.move=a.move; best.value=value; best.depth=1; }
  }
  return best;
}

struct Game {
  Work w[2];
  Consequences after[2];
  int team=0,first=0,end=0,plies=0,result=0,units=0,first_loss=kNone,first_ply=kNone;
  uint64_t trace=0;
  // The published search can run out of supported actions in a hypothetical
  // descendant. Never score a crash as a win. Record the intervention and
  // request its native depth-one iteration. Called from the catch handler.
  do1::Choice recover(Seat& stream,const Policy& p,int side,int ply,const std::runtime_error& error) {
    do1::Choice x;
    if ((p.variant!="champ" && p.variant!="belief") || std::string(error.what())!="no supported move") {
      std::cerr<<"search "<<p.variant<<" at ply "<<ply<<" team "<<team<<std::endl;
      throw;
    }
    if (w[side].unsupported++==0) w[side].first_unsupported=ply;
    auto short_cfg=p.cfg;
    short_cfg.depth=1;
    const Policy retry{short_cfg,p.prior,p.weights,p.dark,p.variant,p.shrink};
    try { x=stream.choose(retry); }
    catch (const std::runtime_error& again) {
      if (std::string(again.what())!="no supported move") throw;
      ++w[side].unextended;
      x=unextended_reference(stream.history,p);
    }
    return x;
  }
  void play(const v5::Deal& d,int swap,const Policy& a,const Policy& b) {
    const auto& rules=a.cfg.rules;
    const auto visibility=mode(a.dark);
    expect_value(a.dark==b.dark && &a.cfg==&b.cfg,"match setup drift");
    team=swap; first=d.first;
    State s;
    init_state(s,d.ranks,d.first,rules);
    std::vector<Seat> streams;
    std::vector<Move> moves;
    streams.reserve(kSeats);
    for (int j=0;j<kSeats;++j) streams.emplace_back(observe(s,j,visibility),a.dark);
    const auto agent=[&](int seat)->const Policy& { return team_of(seat)==team ? a : b; };
    while (s.result==Result::Ongoing) {
      const int actor=s.to_move,side=int(team_of(actor)!=team);
      const auto& p=agent(actor);
      const auto start=Clock::now();
      do1::Choice x;
      try { x=streams[actor].choose(p); }
      catch (const std::runtime_error& error) { x=recover(streams[actor],p,side,s.ply,error); }
      const double elapsed=ms(start);
      expect_value(x.depth>0 && x.nodes>0 && x.nodes<=p.cfg.nodes && std::isfinite(x.value) &&
                   is_legal(s,x.move),"illegal, incomplete or over budget");
      w[side].add(x,elapsed,p);
      const auto e=step(s,x.move,rules);
      moves.push_back(x.move);
      trace=fnv1a(&e.move,sizeof(Move),trace);
      end=int(e.end_reason);
      w[side].contacts+=e.outcome!=Outcome::Move;
      for (int j=0;j<kSeats;++j) {
        const int victim=int(team_of(j)!=team);
        const auto v=observe(s,j,visibility);
        const auto tick=Clock::now();
        streams[j].advance(v,e.move,e.outcome,agent(j));
        w[victim].prefix+=ms(tick);
        w[victim].reveals+=(e.revealed_mask>>j)&1;
        if (e.exit_reason[j]==ExitReason::FlagRemoved) {
          ++w[victim].lost;
          if (first_loss<0) { first_loss=victim; first_ply=s.ply; }
        } else if (e.exit_reason[j]!=ExitReason::None) ++w[victim].retired;
      }
    }
    plies=s.ply; result=int(s.result);
    expect_value(end>0 && plies==int(w[0].us.size()+w[1].us.size()),"game coverage");
    units=(s.result==Result::Truncated || s.result==Result::Draw) ? 1 :
          2*int(bool(team)==(s.result==Result::Team1Wins));
    Consequences::analyze(d,team,a.cfg,moves,result,after);
  }
  void print(int index) const {
    std::cout<<"{\"event\":"<<2*index+team<<",\"pair\":"<<index<<",\"team\":"<<team
      <<",\"first\":"<<first<<",\"plies\":"<<plies<<",\"result\":"<<result
      <<",\"reason\":"<<end<<",\"units\":"<<units<<",\"first_loss\":"<<first_loss
      <<",\"first_ply\":"<<first_ply<<",\"trace\":\""<<trace<<"\",\"a\":";
    w[0].print(); std::cout<<",\"b\":"; w[1].print();
    std::cout<<",\"post\":["; after[0].print(); std::cout<<','; after[1].print();
    std::cout<<"]}"<<std::endl;
  }
};

void arena(const Panel& panel,const Policy& a,const Policy& b,int split,int first,int count) {
  const int workers=panel.params.at("workers").integer(),limit=panel.params.at("block_seconds").integer();
  expect_value((split==1 || split==2) && first>=0 && count>0 && count<=180 && workers>=1 &&
               workers<=12 && limit>0 && limit<1000,"match schedule");
  std::atomic<int> next{0};
  std::mutex logging;
  const auto start=Clock::now();
  std::vector<std::future<void>> active;
  for (int i=0;i<workers;++i) active.push_back(std::async(std::launch::async,[&] {
    while (ms(start)<limit*1000.) {
      const int task=next.fetch_add(1);
      if (task>=count) break;
      const int index=first+task;
      const auto d=panel.deal(split,index);
      Game x,y;
      try { x.play(d,0,a,b); y.play(d,1,a,b); }
      catch (const std::exception&) { std::cerr<<"failed pair "<<index<<std::endl; throw; }
      expect_value(x.first==y.first,"first seat drift");
      if (a.variant==b.variant && a.shrink==b.shrink && a.weights.fingerprint==b.weights.fingerprint)
        expect_value(x.trace==y.trace && x.units+y.units==2 && x.result==y.result,"A/A drift");
      std::lock_guard<std::mutex> guard(logging);
      x.print(index); y.print(index);
    }
  }));
  for (auto& job:active) job.get();
}

int run(int argc,char** argv) {
  expect_value(argc==7 || argc==12 || argc==13,"stage dark version scale weights cases [opponent scale [weights] split first count]");
  const Panel panel;
  panel.print();
  const std::string stage=argv[1];
  expect_value(std::string(argv[2])=="0" || std::string(argv[2])=="1","invalid visibility mode");
  const bool dark=bool(std::stoi(argv[2]));
  const auto prior=panel.model(dark);
  const Forest model(argv[5]);
  const Policy a{panel.cfg,prior,model,dark,argv[3],std::stoi(argv[4])*.01};
  const int cases=std::stoi(argv[6]);
  std::cout<<std::setprecision(12)<<"{\"model\":\""<<model.fingerprint<<"\",\"dark\":"<<int(dark)
    <<",\"variant\":\""<<a.variant<<"\",\"shrink\":"<<a.shrink<<"}"<<std::endl;
  if (stage=="check" && argc==7 && cases>=2 && cases<=48) {
    const auto d=panel.deal(0,0);
    State s;
    init_state(s,d.ranks,d.first,panel.cfg.rules);
    const Policy reference{panel.cfg,prior,model,dark,"champ",0.};
    const History h(observe(s,s.to_move,mode(dark)));
    const auto fallback=unextended_reference(h,reference);
    expect_value(fallback.depth==1 && fallback.nodes>0 && fallback.nodes<=panel.cfg.nodes &&
                 std::isfinite(fallback.value) && is_legal(s,fallback.move),"reference recovery fixture");
    isolation(a,panel.params.at("isolation").integer(),cases);
  } else if (stage=="play" && (argc==12 || argc==13) && cases==0) {
    const Forest second(argc==13 ? argv[9] : argv[5]);
    const Policy b{panel.cfg,prior,second,dark,argv[7],std::stoi(argv[8])*.01};
    arena(panel,a,b,std::stoi(argv[argc-3]),std::stoi(argv[argc-2]),std::stoi(argv[argc-1]));
  } else expect_value(false,"invalid stage");
  return 0;
}
}
int main(int argc,char** argv) {
  try { return hv::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
