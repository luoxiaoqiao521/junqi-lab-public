// HV2 against frozen HV1 (tests/hv1/frozen.h), each deal played twice with teams swapped.
// Usage: arena check <dark> <model> <k_centi> <cases>
//        arena play <split> <dark> <model> <k_centi> <begin> <count> <workers>
#include "player.h"
#include "../../tests/hv1/frozen.h"
#include <deque>
#include <future>

namespace hv2 {
struct Side { double ms=0; long long nodes=0; int moves=0; };

struct Match {
  int pair=0,swap=0,result=0,plies=0,units=0,first_loss=-1;
  Side side[2];  // 0 HV2, 1 HV1
  void play(const Panel& panel,const Bundle& champion,const Hv2& hv2,int split,int index,int swapped,bool oracle=false,bool reply_oracle=false) {
    pair=index; swap=swapped;
    const bool dark=hv2.fp.dark;
    const auto d=panel.deal(split,index);
    const auto& rules=panel.cfg.rules;
    State s;
    init_state(s,d.ranks,d.first,rules);
    std::vector<Seat> mine;
    std::vector<Player> theirs;
    mine.reserve(kSeats); theirs.reserve(kSeats);
    for (int j=0;j<kSeats;++j) {
      const auto v=observe(s,j,mode(dark));
      mine.emplace_back(v,dark); theirs.emplace_back(champion,v);
    }
    const auto is_hv2=[&](int seat) { return team_of(seat)==swap; };
    while (s.result==Result::Ongoing) {
      const int actor=s.to_move,k=is_hv2(actor) ? 0 : 1;
      const auto start=Clock::now();
      std::function<Move(Move)> reply=[&](Move a) {  // the real opponent's answer to our hypothetical move
        State s2=s;
        const auto e2=step(s2,a,rules);
        if (s2.result!=Result::Ongoing || is_hv2(s2.to_move)) return Move{};
        Player p=theirs[s2.to_move];
        p.advance(observe(s2,s2.to_move,mode(dark)),e2.move,e2.outcome);
        return p.choose().move;
      };
      g_reply_oracle=k==0 && reply_oracle ? &reply : nullptr;
      const auto x=k==0 ? hv2.choose(mine[actor],oracle ? &s : nullptr) : theirs[actor].choose();
      g_reply_oracle=nullptr;
      side[k].ms+=ms(start); side[k].nodes+=x.nodes; ++side[k].moves;
      expect_value(is_legal(s,x.move),"illegal match move");
      const auto e=step(s,x.move,rules);
      for (int j=0;j<kSeats;++j) {
        const auto v=observe(s,j,mode(dark));
        if (is_hv2(j)) mine[j].advance(v,e.move,e.outcome,hv2.fp.policy);
        else theirs[j].advance(v,e.move,e.outcome);
        if (e.exit_reason[j]==ExitReason::FlagRemoved && first_loss<0) first_loss=is_hv2(j) ? 0 : 1;
      }
    }
    plies=s.ply; result=int(s.result);
    const bool decided=s.result==Result::Team0Wins || s.result==Result::Team1Wins;
    units=!decided ? 1 : 2*int((s.result==Result::Team0Wins)==(swap==0));
  }
  void print() const {
    std::cout<<"{\"pair\":"<<pair<<",\"swap\":"<<swap<<",\"result\":"<<result<<",\"plies\":"<<plies
      <<",\"units\":"<<units<<",\"first_loss\":"<<first_loss;
    for (int k=0;k<2;++k) std::cout<<",\""<<(k ? "hv1" : "hv2")<<"\":["<<side[k].moves<<','<<side[k].ms<<','<<side[k].nodes<<']';
    std::cout<<"}"<<std::endl;
  }
};

// With k=0 HV2 must reproduce frozen HV1 move for move.
inline int parity(const Panel& panel,const Bundle& champion,const Hv2& hv2,int games) {
  int checked=0;
  for (int g=0;g<games;++g) {
    const auto d=panel.deal(1,g);
    State s;
    init_state(s,d.ranks,d.first,panel.cfg.rules);
    std::vector<Seat> mine;
    std::vector<Player> theirs;
    for (int j=0;j<kSeats;++j) {
      const auto v=observe(s,j,mode(hv2.fp.dark));
      mine.emplace_back(v,hv2.fp.dark); theirs.emplace_back(champion,v);
    }
    while (s.result==Result::Ongoing && s.ply<120) {
      const auto x=hv2.choose(mine[s.to_move]),y=theirs[s.to_move].choose();
      expect_value(identical(x,y),"k=0 parity with frozen HV1");
      ++checked;
      const auto e=step(s,y.move,panel.cfg.rules);
      for (int j=0;j<kSeats;++j) {
        const auto v=observe(s,j,mode(hv2.fp.dark));
        mine[j].advance(v,e.move,e.outcome,hv2.fp.policy); theirs[j].advance(v,e.move,e.outcome);
      }
    }
  }
  return checked;
}

int run(int argc,char** argv) {
  expect_value(argc>=6,"see usage");
  const std::string stage=argv[1];
  const Panel panel;
  if (stage=="check") {
    const bool dark=std::stoi(argv[2])!=0;
    const FrozenParts fp(panel,dark);
    const Bundle champion(dark);
    const Value zero(argv[3],0),value(argv[3],.01*std::stoi(argv[4]));
    const int cases=std::stoi(argv[5]);
    const int same=parity(panel,champion,Hv2{fp,zero},2);
    const int contacts=isolation(Hv2{fp,value},panel.params.at("isolation").integer()+7,cases);
    std::cout<<"{\"dark\":"<<dark<<",\"parity_moves\":"<<same<<",\"isolation_cases\":"<<cases
             <<",\"collision_prefixes\":"<<contacts<<",\"model_fnv\":\""<<value.fingerprint<<"\"}"<<std::endl;
    return 0;
  }
  expect_value((stage=="play" || stage=="oracle" || stage=="replyoracle") && argc==9,"play|oracle|replyoracle split dark model k_centi begin count workers");
  const bool oracle=stage=="oracle",reply_oracle=stage=="replyoracle";  // diagnosis only: HV2 side searches with true identities
  const int split=std::stoi(argv[2]);
  const bool dark=std::stoi(argv[3])!=0;
  const FrozenParts fp(panel,dark);
  const Bundle champion(dark);
  const Value value(argv[4],.01*std::stoi(argv[5]));
  const Hv2 hv2{fp,value};
  const int begin=std::stoi(argv[6]),count=std::stoi(argv[7]),workers=std::stoi(argv[8]);
  expect_value(split>=0 && split<3 && begin>=0 && count>0 && workers>0 && workers<=32,"range");
  std::deque<std::future<Match>> active;
  int next=0;
  while (true) {
    while (int(active.size())<workers && next<2*count)
      active.push_back(std::async(std::launch::async,[&,g=next++] {
        Match m; m.play(panel,champion,hv2,split,begin+g/2,g%2,oracle,reply_oracle); return m;
      }));
    if (active.empty()) break;
    active.front().get().print();
    active.pop_front();
  }
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
