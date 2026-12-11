#include "mirror.h"
#include "../../core/expect.h"
#include "../../sim/config.h"
#include <iostream>

namespace {
using namespace cw_test;

void verify_board(const Mirror& mirror,const Rules& ccw,const Rules& cw) {
  const auto& board=Board::get();
  for (int s=0;s<kSeats;++s) {
    int a=s,b=mirror_seat(s);
    for (int offset=0;offset<kSeats;++offset) {
      expect_value(b==mirror_seat(a) && team_of(a)==team_of(b),"seat or team differs");
      a=next_seat(a,ccw);
      b=next_seat(b,cw);
    }
  }
  for (int n=0;n<kNodes;++n) {
    const auto& a=board.node(n);
    const auto& b=board.node(mirror.node(n));
    expect_value(mirror.node(mirror.node(n))==n && a.kind==b.kind && a.rail==b.rail &&
                 mirror_seat(a.seat)==b.seat,"node mapping differs");
    if (a.seat!=kNone) expect_value(a.r==b.r && a.c==4-b.c,"local coordinates differ");
    for (const auto edges:{&Board::road,&Board::rail_adj}) {
      const auto& before=(board.*edges)(n);
      const auto& after=(board.*edges)(mirror.node(n));
      expect_value(before.size()==after.size(),"edge count differs");
      for (const auto to:before)
        expect_value(std::count(after.begin(),after.end(),mirror.node(to))==1,"mapped edge missing");
    }
  }
  for (int line=0;line<board.line_count();++line) {
    auto mapped=board.line(line);
    for (auto& node:mapped) node=mirror.node(node);
    bool found=false;
    for (int other=0;other<board.line_count();++other) {
      const auto& nodes=board.line(other);
      found|=mapped==nodes || std::equal(mapped.begin(),mapped.end(),nodes.rbegin(),nodes.rend());
    }
    expect_value(found,"mapped straight rail missing");
  }
}

template<class T,size_t N>
bool same(const T (&a)[N],const T (&b)[N]) {
  return std::equal(a,a+N,b);
}

void compare(const State& a,const State& b) {
  expect_value(same(a.seat_at,b.seat_at) && same(a.rank_at,b.rank_at) && same(a.id_at,b.id_at) &&
               same(a.node_of,b.node_of) && same(a.rank_of,b.rank_of) && same(a.alive,b.alive) &&
               same(a.out,b.out) && same(a.flag_revealed,b.flag_revealed) &&
               a.to_move==b.to_move && a.ply==b.ply && a.no_progress==b.no_progress &&
               a.result==b.result && a.match==b.match,"mirrored referee state differs");
}

void compare_step(const Mirror& mirror,const StepInfo& a,const StepInfo& b) {
  expect_value(mirror.move(a.move)==b.move && mirror_seat(a.seat)==b.seat &&
               a.outcome==b.outcome && a.end_reason==b.end_reason &&
               mirror.mask(a.eliminated_mask)==b.eliminated_mask &&
               mirror.mask(a.revealed_mask)==b.revealed_mask &&
               mirror.mask(a.skipped_mask)==b.skipped_mask,"mirrored event differs");
  for (int seat=0;seat<kSeats;++seat)
    expect_value(a.exit_reason[seat]==b.exit_reason[mirror_seat(seat)],"retirement reason differs");
}

struct Counts {
  unsigned plies=0,collisions=0,eliminations=0,reveals=0,skips=0,terminals=0;
};

void game(const Mirror& mirror,const Rules& ccw,const Rules& cw,int seed,Counts& counts) {
  Rng rng(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{}, mirrored[kSeats][kPiecesPerSeat]{};
  for (auto& row:layouts) generate_layout(row,rng);
  for (int id=0;id<kPieces;++id) {
    const int mapped=mirror.piece(id);
    mirrored[mapped/kPiecesPerSeat][mapped%kPiecesPerSeat]=layouts[id/kPiecesPerSeat][id%kPiecesPerSeat];
  }
  for (const auto& row:mirrored) expect_value(valid_layout(row),"mirrored opening is illegal");
  const int first=ccw.random_first_seat ? static_cast<int>(rng.below(kSeats)) : 0;
  State a,b;
  init_state(a,layouts,first,ccw);
  init_state(b,mirrored,mirror_seat(first),cw);
  compare(mirror.state(a),b);
  std::vector<Move> a_moves,b_moves,expected;
  while (a.result==Result::Ongoing) {
    legal_moves(a,a_moves);
    legal_moves(b,b_moves);
    expect_value(!a_moves.empty(),"no legal move at active root");
    const auto action=a_moves[rng.below(static_cast<uint32_t>(a_moves.size()))];
    expected.clear();
    for (const auto move:a_moves) expected.push_back(mirror.move(move));
    const auto by_node=[](Move x,Move y) { return x.from==y.from ? x.to<y.to : x.from<y.from; };
    std::sort(expected.begin(),expected.end(),by_node);
    std::sort(b_moves.begin(),b_moves.end(),by_node);
    expect_value(expected==b_moves,"mirrored legal set differs");
    const auto event=step(a,action,ccw);
    compare_step(mirror,event,step(b,mirror.move(action),cw));
    compare(mirror.state(a),b);
    ++counts.plies;
    counts.collisions+=event.outcome!=Outcome::Move;
    counts.eliminations+=event.eliminated_mask!=0;
    counts.reveals+=event.revealed_mask!=0;
    counts.skips+=event.skipped_mask!=0;
  }
  ++counts.terminals;
}
}

int main(int argc,char** argv) {
  if (argc==2 && std::string(argv[1])=="--slots") {
    const Mirror mirror;
    for (int i=0;i<kPiecesPerSeat;++i) std::cout<<(i?" ":"")<<mirror.piece(i);
    std::cout<<'\n';
    return 0;
  }
  if (argc!=3) return 2;
  int seed=0;
  try {
    Rules ccw,cw;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),ccw,error) && ccw.ccw &&
                 parse_rules(read_text(argv[2]),cw,error) && !cw.ccw,"invalid mirror profiles");
    const Mirror mirror;
    verify_board(mirror,ccw,cw);
    Counts counts;
    for (seed=616001;seed<=616200;++seed) game(mirror,ccw,cw,seed,counts);
    expect_value(counts.collisions && counts.eliminations && counts.terminals==200 &&
                 (!cw.marshal_reveals_flag || counts.reveals),"missing mirror event coverage");
    std::cout<<"{\"games\":"<<counts.terminals<<",\"plies\":"<<counts.plies
             <<",\"collision_plies\":"<<counts.collisions<<",\"elimination_plies\":"<<counts.eliminations
             <<",\"reveal_plies\":"<<counts.reveals<<",\"skip_plies\":"<<counts.skips
             <<",\"ccw_hash\":\""<<rules_hash(ccw)<<"\",\"cw_hash\":\""<<rules_hash(cw)<<"\"}\n";
  } catch (const std::exception& error) {
    std::cerr<<"CW mirror failure at seed "<<seed<<": "<<error.what()<<'\n';
    return 1;
  }
}
