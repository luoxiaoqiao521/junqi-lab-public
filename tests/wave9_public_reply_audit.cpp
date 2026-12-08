// Trusted adjudication after both players have committed their public choices.
#include "../sim/replay.h"
#include "../sim/arena_protocol.h"
#include <set>
#include "wave9_sacrifice_fixture.h"

namespace {
using namespace jq;

bool won(const State& s,int team) {
  return s.result==Result(1+team);
}

void audit(const State& root,const Rules& rules) {
  const int seat=root.to_move, team=seat%2;
  std::vector<Move> options;
  legal_moves(root,options);
  std::cout<<"{\"ply\":"<<root.ply+1<<",\"rows\":[";
  bool comma=false;
  for(auto m:options) {
    State child=root;
    step(child,m,rules);
    bool next_flag=false,ally_flag=false,next_team=won(child,1-team);
    if(child.result==Result::Ongoing && child.to_move%2!=team) {
      std::vector<Move> replies;
      legal_moves(child,replies);
      for(auto r:replies) {
        const bool captures_home=child.seat_at[r.to]==seat && child.rank_at[r.to]==Flag;
        auto leaf=child;
        step(leaf,r,rules);
        next_flag|=captures_home && leaf.out[seat];
        ally_flag|=child.seat_at[r.to]==(seat^2) && child.rank_at[r.to]==Flag && leaf.out[seat^2];
        next_team|=won(leaf,1-team);
      }
    }
    if(comma)std::cout<<',';
    comma=true;
    std::cout<<'['<<int(m.from)<<','<<int(m.to)<<','<<won(child,team)<<','<<next_team
             <<','<<child.out[seat]<<','<<next_flag<<','<<ally_flag<<','
             <<(root.rank_at[m.to]==Flag && child.out[root.seat_at[m.to]])<<']';
  }
  std::cout<<"]}\n";
}

int run(int argc,char** argv) {
  expect_value(argc==5,"expected rules opening first tape");
  Rules rules; std::string error;
  expect_value(parse_rules(read_text(argv[1]),rules,error),"rules");
  int8_t layout[kSeats][kPiecesPerSeat]{};
  std::ifstream file(argv[2]);
  for(auto& row:layout) {
    for(auto& slot:row) {
      int n=-1; expect_value(bool(file>>n) && n>=Flag && n<RankCount,"rank"); slot=int8_t(n);
    }
    expect_value(valid_layout(row),"layout");
  }
  if(std::string(argv[3])=="fixture")return sacrifice_fixture(rules,layout,std::stoi(argv[4]));
  const int first=std::stoi(argv[3]); expect_value(first>=0 && first<kSeats,"seat");
  State s; init_state(s,layout,first,rules);
  auto tape=parse_json(read_text(argv[4]));
  std::set<int> roots;
  for(const auto& n:tape.at("roots").array)roots.insert(n.integer());
  for(const auto& e:tape.at("events").array) {
    if(roots.erase(s.ply+1))audit(s,rules);
    const Move m{uint8_t(e.array[2].integer()),uint8_t(e.array[3].integer())};
    expect_value(is_legal(s,m),"invalid archive move");
    auto info=step(s,m,rules);
    std::ostringstream os; arena_event_json(os,arena_public_event(s.ply,info));
    expect_value(dump_json(e)==os.str(),"event drift");
  }
  expect_value(roots.empty(),"missing requested roots");
  return 0;
}
}
int main(int argc,char** argv) {
  try{return run(argc,argv);}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
