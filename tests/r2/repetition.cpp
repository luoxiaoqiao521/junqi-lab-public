#include "diagnostic.h"
#include "../full_information_fixtures.h"
#include "../../sim/arena_development_turn.h"
#include "../../sim/selfplay_arena.h"

using namespace jq;
using namespace jq::r2;

namespace {
template<class... Fields> void read(Fields&... fields) {
  expect_value(bool((std::cin>>...>>fields)),"incomplete R2 input");
}

Move checked_move(const State& state,int actor,int from,int to) {
  expect_value(state.result==Result::Ongoing && actor==state.to_move &&
               from>=0 && from<kNodes && to>=0 && to<kNodes,"invalid R2 transition");
  const Move move{static_cast<uint8_t>(from),static_cast<uint8_t>(to)};
  expect_value(is_legal(state,move),"illegal R2 transition");
  return move;
}

void print_counts(const Counts& row) {
  std::cout<<"{\"repeat\":"<<row.repeat<<",\"referee_repeat\":"<<row.referee_repeat
           <<",\"swing\":"<<row.swing<<",\"escape\":"<<row.escape<<'}';
}

template<class Replay>
void game(size_t index,State state,const Rules& rules,int plies,int ending,Replay replay,bool panel=false) {
  expect_value(plies>0 && plies<=rules.truncation_cap,"invalid R2 ply count");
  Diagnostics diagnostic(state);
  Counts total;
  std::array<Counts,kSeats> seats{};
  for (int i=0;i<plies;++i) {
    const auto before=state;
    const auto event=replay(state);
    const auto facts=diagnostic.advance(before,state,event,rules);
    total.add(facts);
    seats[event.seat].add(facts);
  }
  const Result result=panel && state.result==Result::Ongoing && state.ply==400 ? Result::Truncated : state.result;
  expect_value(result!=Result::Ongoing && int(result)==ending && state.ply==plies,"R2 ending differs");
  std::cout<<"{\"index\":"<<index<<",\"plies\":"<<plies<<",\"result\":"<<ending<<",\"counts\":";
  print_counts(total);
  std::cout<<",\"seats\":[";
  for (int seat=0;seat<kSeats;++seat) {
    if (seat) std::cout<<',';
    print_counts(seats[seat]);
  }
  std::cout<<"]}\n";
}

void arena(const SelfplayArena& cfg,size_t index) {
  uint64_t seed, rules, observation, prior;
  int plies, ending, first;
  read(seed,rules,observation,prior,plies,ending,first);
  const size_t opening=cfg.candidate ? index/kSeats : index;
  expect_value(index<cfg.games && seed==cfg.first_seed+opening && rules==cfg.rule_hash &&
               observation==cfg.observation_hash && prior==cfg.prior_hash,"R2 arena provenance differs");
  auto state=arena_start(cfg,seed,opening);
  expect_value(state.to_move==first,"R2 arena first actor differs");
  game(index,state,cfg.rules,plies,ending,[&](State& board) {
    int actor, flags, quiet, from, to;
    read(actor,flags,quiet,from,to);
    const auto move=checked_move(board,actor,from,to);
    const auto view=observe(board,actor);
    expect_value(view.revealed_flags==flags && view.quiet_clock==quiet,"R2 arena clock or flags differ");
    for (int n=0;n<kNodes;++n) {
      int owner, rank;
      read(owner,rank);
      expect_value(owner==view.seat_at(n) && rank==view.rank_at(n),"R2 arena observation differs");
    }
    return step(board,move,cfg.rules);
  });
}

void panel(const Rules& rules,size_t index) {
  uint64_t seed, fingerprint;
  int first, ending, plies;
  read(seed,fingerprint,first,ending,plies);
  SelfplayArena cfg;
  cfg.rules=rules;
  auto state=arena_start(cfg,seed,0);
  uint64_t expected=0;
  for (int seat=0;seat<kSeats;++seat)
    for (int slot=0;slot<kPiecesPerSeat;++slot)
      expected=mix_seed(expected,state.rank_at[layout_slot_node(seat,slot)]+1);
  expect_value(first==state.to_move && fingerprint==expected && plies<=400,"R2 panel opening differs");
  game(index,state,rules,plies,ending,[&](State& board) {
    std::array<int,8> stored{};
    for (int& field:stored) read(field);
    const auto move=checked_move(board,stored[1],stored[2],stored[3]);
    const auto event=step(board,move,rules);
    const auto row=arena_public_event(board.ply,event);
    const std::array<int,8> expected_row{row.ply,row.actor,row.from,row.to,row.collision,row.reveal,row.retired,row.skipped};
    expect_value(stored==expected_row,"R2 panel event differs from replay");
    return event;
  },true);
}

void key_fixture() {
  auto view=observe(c5::two_flags(),0);
  PublicRepetition early, late;
  expect_value(!early.record(view) && !late.record(view),"opening already repeated");
  auto different=view;
  different.turn=1;
  expect_value(!(public_position_key(view)==public_position_key(different)),"missing turn in key");
  for (size_t i=0;i<repetition_window;++i) early.record(different);
  for (size_t i=1;i<repetition_window;++i) late.record(different);
  view.ply=24;
  view.quiet_clock=24;
  expect_value(late.record(view) && !early.record(view),"24-ply repetition boundary differs");
}

void isolation(int test,const Rules& rules) {
  const int actor=test%kSeats, enemy=(actor+1)%kSeats;
  auto a=c5::two_flags(actor);
  const int flag=c5::point(enemy,5,1), decoy=c5::point(enemy,5,3);
  c5::put(a,enemy,1,decoy,Mine);
  c5::put(a,enemy,2,c5::point(enemy,4,2),Marshal);
  const int source=c5::point(actor,4,2), target=c5::point(actor,3,2);
  c5::put(a,actor,1,source,Platoon+test/kSeats);
  auto b=a;
  std::swap(b.rank_at[flag],b.rank_at[decoy]);
  std::swap(b.rank_of[b.id_at[flag]],b.rank_of[b.id_at[decoy]]);
  Diagnostics left(a,false),right(b,false);
  for (int turn=0;turn<8;++turn) {
    const auto x=a,y=b;
    const int seat=x.to_move;
    const bool back=turn%4>=2;
    const int from=seat==actor ? (back?target:source) : c5::point(enemy,4,back?3:2);
    const int to=seat==actor ? (back?source:target) : c5::point(enemy,4,back?2:3);
    const auto action=checked_move(x,seat,from,to);
    const auto event=step(a,action,rules), other=step(b,action,rules);
    const auto l=left.advance(x,a,event,rules), r=right.advance(y,b,other,rules);
    expect_value(same_observation(observe(a,actor),observe(b,actor)),"R2 isolation input changed");
    const auto truth_a=tactical::detail::position_key(a), truth_b=tactical::detail::position_key(b);
    expect_value(truth_a.pieces!=truth_b.pieces,"R2 hidden swap is vacuous");
    expect_value(l.repeat==(turn>=3) && l.referee_repeat==(turn>=3),"R2 known repetition ply differs");
    if (seat==actor)
      expect_value(l.repeat==r.repeat && l.swing==r.swing && l.escape==r.escape &&
                   l.goals.contact==r.goals.contact && l.goals.threat==r.goals.threat &&
                   l.goals.approach==r.goals.approach && l.goals.guard==r.goals.guard &&
                   l.goals.relief==r.goals.relief && l.goals.information==r.goals.information,
                   "R2 actor facts changed under substitution");
  }
}

void purposes_fixture(const Rules& rules) {
  auto state=c5::two_flags();
  const int from=c5::point(0,3,2), camp=c5::point(0,3,3);
  c5::put(state,0,1,from,Platoon);
  c5::put(state,1,1,c5::point(0,2,2),Marshal);
  auto after=state;
  Diagnostics episode(state,false);
  const auto move=checked_move(after,0,from,camp);
  const auto event=step(after,move,rules);
  const auto escaped=episode.advance(state,after,event,rules);
  expect_value(escaped.escape && escaped.goals.relief && !escaped.goals.contact && !escaped.swing,
               "R2 escape to camp missed");
  state=c5::two_flags();
  const std::array<int,2> starts{c5::point(2,2,1),c5::point(3,2,1)};
  const std::array<int,2> ends{c5::point(2,3,1),c5::point(3,3,1)};
  for (int seat=0;seat<2;++seat) c5::put(state,seat,1,starts[seat],Platoon);
  Diagnostics cycle(state,false);
  for (int turn=0;turn<8;++turn) {
    const auto before=state;
    const int actor=state.to_move;
    const bool back=turn%4>=2;
    const auto action=checked_move(state,actor,back?ends[actor]:starts[actor],back?starts[actor]:ends[actor]);
    const auto info=step(state,action,rules);
    const auto facts=cycle.advance(before,state,info,rules);
    expect_value(facts.swing==(turn>=2) && !facts.escape,"R2 quiet-return swing differs");
  }
}
}

int main(int argc,char** argv) {
  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);
  try {
    const std::string mode=argc>1 ? argv[1] : "";
    if (mode=="fixtures" && argc==2) {
      key_fixture();
      const auto rules=c5::oracle_rules(Rules{},70);
      purposes_fixture(rules);
      for (int i=0;i<16;++i) isolation(i,rules);
      std::cout<<"PASS R2 repetition at 24 plies, known cycle, quiet swings, camp escape, hidden swaps 16/16\n";
      return 0;
    }
    size_t index;
    if (mode=="arena" && argc>=10) {
      const auto cfg=arena_arguments(argc,argv);
      while (std::cin>>index) arena(cfg,index);
    } else if (mode=="panel" && argc==3) {
      Rules rules;
      std::string error;
      expect_value(parse_rules(read_text(argv[2]),rules,error),"invalid R2 panel rules");
      while (std::cin>>index) panel(rules,index);
    } else return 2;
    return std::cin.eof()?0:3;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
