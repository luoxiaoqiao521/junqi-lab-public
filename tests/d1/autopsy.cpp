#include "diagnostic.h"
#include "../../sim/archive_review.h"
#include "../../sim/arena_development_turn.h"
#include "../../sim/selfplay_arena.h"

namespace d1 {
template<class T> void read(T& out) {
  expect_value(bool(std::cin>>out),"incomplete D1 wire");
}

inline uint64_t observed_cells(const Observation& view) {
  std::array<uint8_t,kNodes> cells{};
  for (int n=0;n<kNodes;++n) if (view.seat_at(n)>=0)
    cells[n]=static_cast<uint8_t>(1+view.seat_at(n)*(RankCount+1)+view.rank_at(n)+1);
  return fnv1a(cells.data(),cells.size());
}

inline Game generated(char source,const Rules& rules,int plies,int result) {
  uint64_t seed, fingerprint;
  int first;
  read(seed); read(fingerprint); read(first);
  SelfplayArena cfg;
  cfg.rules=rules;
  auto root=arena_start(cfg,seed,0);
  expect_value(root.to_move==first && plies>0,"generated start mismatch");
  if (source!='A') {
    uint64_t expected=0;
    for (int rank:root.rank_of) expected=mix_seed(expected,rank+1);
    expect_value(expected==fingerprint,"panel opening mismatch");
  }
  Game game;
  game.frames.push_back(root);
  for (int i=0;i<plies;++i) {
    std::array<int,8> fields{};
    const int count=source=='A' ? 5 : 8;
    for (int k=0;k<count;++k) read(fields[k]);
    const auto [seq,seat,from,to,outcome,reveal,retired,skipped]=fields;
    expect_value(seq==i+1 && seat==root.to_move && from>=0 && from<kNodes && to>=0 && to<kNodes,
                 "generated move wire mismatch");
    if (source=='A') {
      unsigned flags;
      uint64_t signature;
      read(flags); read(signature);
      const auto view=observe(root,seat);
      expect_value(outcome==view.quiet_clock && flags==view.revealed_flags &&
                   signature==observed_cells(view),"arena observation differs from native replay");
    }
    const Move move{static_cast<uint8_t>(from),static_cast<uint8_t>(to)};
    expect_value(is_legal(root,move),"illegal generated move");
    const auto event=step(root,move,rules);
    if (source!='A') expect_value(outcome==int(event.outcome) && reveal==event.revealed_mask &&
        retired==event.eliminated_mask && skipped==event.skipped_mask,"panel event mismatch");
    game.frames.push_back(root);
    game.events.push_back(event);
  }
  if (source!='A' && plies==400 && root.result==Result::Ongoing)
    game.frames.back().result=Result::Truncated;
  expect_value(int(game.frames.back().result)==result,"generated settlement mismatch");
  return game;
}

inline Game archive(Rules& rules,int plies,int result) {
  int first, ccw, reveal;
  std::string tape;
  read(first); read(ccw); read(reveal); read(tape);
  rules.ccw=ccw!=0;
  rules.marshal_reveals_flag=reveal==1;
  ArchiveRows rows(decode_archive_tape(tape));
  expect_value(archive_first_seat(rows)==first,"archive first mismatch");
  ArchiveReview review;
  review.render_frames=false;
  init_state(review.state,rows.layouts,first,rules);
  Game game;
  for (int i=0;i<rows.entries;++i) {
    const auto row=rows.row(i);
    if (rows.byte(row)==95) {
      game.frames.push_back(review.state);
      review.play(rows,row,i+1,rules);
      game.events.push_back(review.last);
    } else {
      expect_value(rows.byte(row)==245,"archive control mismatch");
      review.control(rows,row,i+1,rules);
    }
  }
  expect_value(review.ended && review.captured_flag==kNone && int(review.state.result)==result &&
               review.state.ply==plies,"archive settlement mismatch");
  game.frames.push_back(review.state);
  return game;
}

template<class T,size_t N> void numbers(const std::array<T,N>& data) {
  std::cout<<'[';
  bool comma=false;
  for (const T item:data) {
    if (comma) std::cout<<',';
    comma=true;
    std::cout<<item;
  }
  std::cout<<']';
}

inline void print_card(const Card& card,int seq,uint64_t rule_hash) {
  std::cout<<"{\"seq\":"<<seq<<",\"collision\":"<<card.collision<<",\"difference\":"<<card.difference
    <<",\"result\":"<<card.result<<",\"reason\":"<<card.reason<<",\"rule_hash\":\""<<rule_hash<<"\",\"moves\":[";
  const char* comma="";
  for (const auto& r:card.rows) {
    std::cout<<comma;
    numbers(std::array<int,10>{r.seat,r.quiet,r.stage,r.tail,r.posture,r.repeated,
                              r.referee_repeat,r.rocking,int(r.purpose),r.margin});
    comma=",";
  }
  std::cout<<"],\"probes\":[";
  comma="";
  for (const auto& p:card.probes) {
    std::cout<<comma;
    numbers(std::array<int64_t,6>{p.ply,p.value,p.depth,p.exhausted,p.route,static_cast<int64_t>(p.visited)});
    comma=",";
  }
  std::cout<<"]}\n";
}

struct Summary {
  // Count, no target, public repeat, referee repeat, swing, escape, longest,
  // then each of the eight overlapping purpose categories.
  using Counts=std::array<int,15>;
  std::map<std::tuple<int,int,int>,Counts> measures;
  std::array<int,ReasonCount> reasons{};
  std::array<int,6> probes{};
  int games=0, plies=0, static_draws=0;

  void add(const Card& card,int quiet_limit,int depth) {
    ++games;
    ++reasons[card.reason];
    plies+=static_cast<int>(card.rows.size());
    static_draws+=card.rows.back().quiet>=quiet_limit;
    probes[0]+=static_cast<int>(card.probes.size());
    for (const auto& p:card.probes) {
      probes[1]+=p.exhausted;
      probes[2]+=p.value!=0;
      probes[3]+=p.route!=0;
      probes[4]+=p.depth>=depth;
      probes[5]+=static_cast<int>(p.visited);
    }
    std::map<std::tuple<int,int,int>,int> streaks;
    for (const auto& row:card.rows) {
      accumulate(row,row.stage,streaks);
      if (row.tail) accumulate(row,3,streaks);
    }
  }

  void accumulate(const Row& row,int stage,std::map<std::tuple<int,int,int>,int>& streaks) {
    for (int posture:{row.posture,2}) {
      const auto key=std::make_tuple(row.seat,stage,posture);
      auto& c=measures[key];
      const bool empty=(row.purpose & ~unsigned(Shift))==0;
      ++c[0]; c[1]+=empty; c[2]+=row.repeated; c[3]+=row.referee_repeat;
      c[4]+=row.rocking; c[5]+=(row.purpose&Escape)!=0;
      auto& streak=streaks[key];
      streak=empty ? streak+1 : 0;
      c[6]=std::max(c[6],streak);
      for (int p=0;p<8;++p) c[7+p]+=(row.purpose&(1u<<p))!=0;
    }
  }

  void print() const {
    std::cout<<"{\"games\":"<<games<<",\"plies\":"<<plies<<",\"static_draws\":"<<static_draws<<",\"reasons\":";
    numbers(reasons);
    std::cout<<",\"probes\":";
    numbers(probes);
    std::cout<<",\"measures\":[";
    const char* comma="";
    for (const auto& [key,c]:measures) {
      const auto [seat,stage,posture]=key;
      std::cout<<comma<<'['<<seat<<','<<stage<<','<<posture<<',';
      numbers(c);
      std::cout<<']';
      comma=",";
    }
    std::cout<<"]}\n";
  }
};

inline Rules load_rules(const std::string& path,bool human=false) {
  auto text=read_text(path);
  if (human) text=archive_review_rules(text,false);
  Rules rules;
  std::string error;
  expect_value(parse_rules(text,rules,error),"D1 rules rejected");
  return rules;
}

inline void fixture_round_trip(State state,const Rules& rules) {
  Game game;
  std::array<Move,kSeats> opening{};
  game.frames.push_back(state);
  for (int i=0;i<8;++i) {
    const int seat=state.to_move;
    auto move=opening[seat];
    if (i<4) {
      std::vector<Move> legal;
      legal_moves(state,legal);
      const auto local=[&](Move candidate) {
        const auto& board=Board::get();
        return state.seat_at[candidate.to]==kNone && board.node(candidate.to).kind==NodeKind::Camp &&
            board.node(candidate.from).seat==seat && board.node(candidate.to).seat==seat;
      };
      const auto found=std::find_if(legal.begin(),legal.end(),local);
      expect_value(found!=legal.end(),"D1 fixture needs unoccupied local camp");
      move=*found;
      opening[seat]={move.to,move.from};
    }
    expect_value(is_legal(state,move),"D1 fixture move was illegal");
    game.events.push_back(step(state,move,rules));
    game.frames.push_back(state);
    if (i>=4) expect_value(move_history(game,i,seat,game.frames[i].id_at[move.from],move)&1,
                            "D1 did not recognize same-piece return");
  }
  expect_value(state.no_progress==8 && repeats_referee(game,8,state) &&
      repeats_public(game,8,game.events.back().seat,state),"D1 missed legal eight-ply round trip");
}

inline void fixtures(const Rules& rules) {
  SelfplayArena cfg;
  cfg.rules=rules;
  auto a=arena_start(cfg,42,0), b=a;
  fixture_round_trip(a,rules);
  expect_value(material(a)==0,"D1 opening material mismatch");
  b.ply=4;
  b.no_progress=4;
  expect_value(referee_equal(a,b) && public_equal(observe(a,0),observe(b,0)),"D1 clock invariance");
  int one=kNone, two=kNone;
  for (int n=0;n<kNodes;++n) if (b.seat_at[n]==1) {
    if (one<0) one=n;
    if (b.rank_at[n]!=b.rank_at[one]) { two=n; break; }
  }
  expect_value(two>=0,"D1 missing truth control");
  std::swap(b.rank_at[one],b.rank_at[two]);
  expect_value(!referee_equal(a,b) && public_equal(observe(a,0),observe(b,0)),"D1 public separation");
  b.to_move=static_cast<int8_t>((a.to_move+1)%4);
  expect_value(!public_equal(observe(a,0),observe(b,0)),"D1 action order missing");
  Card c;
  c.result=int(Result::Draw);
  c.difference=leading;
  c.rows={{0,0,0,1,1,1,1,1},{1,0,0,1,-1,1,1,0,Escape}};
  c.probes={{0,0,6,0,0,100}};
  expect_value(classify(c)==LeadingRock,"D1 leading sway priority");
  c.probes[0].value=-1;
  expect_value(classify(c)==MissedWin,"D1 proof priority");
  c.result=int(Result::Truncated);
  expect_value(classify(c)==Cutoff,"D1 cutoff priority");
  std::cout<<"PASS D1 repetition and classification fixtures\n";
}
}

int main(int argc,char** argv) {
  using namespace d1;
  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);
  const char* stage="configuration";
  bool private_input=false;
  try {
    if (argc==3 && std::string(argv[1])=="--fixtures") {
      fixtures(load_rules(argv[2]));
      return 0;
    }
    if (argc!=6) return 2;
    const int depth=std::stoi(argv[1]);
    expect_value(depth==4 || depth==6,"invalid D1 horizon");
    const auto human=load_rules(argv[2],true), dark=load_rules(argv[3]), reveal=load_rules(argv[4]);
    const auto prior=load_opening_prior(argv[5]);
    Summary summary;
    char source;
    while (std::cin>>source) {
      private_input|=source=='G';
      stage="input header";
      int id, result, plies, t1_seats, with_prior;
      read(id); read(result); read(plies); read(t1_seats); read(with_prior);
      expect_value(std::string("AGDR").find(source)!=std::string::npos &&
                   (result==int(Result::Draw) || result==int(Result::Truncated)),"invalid D1 record");
      auto rules=source=='G' ? human : source=='R' ? reveal : dark;
      stage="native replay";
      const auto game=source=='G' ? archive(rules,plies,result) : generated(source,rules,plies,result);
      stage="draw diagnosis";
      const auto card=Analyze(game,rules,t1_seats!=0,with_prior ? &prior->weights : nullptr).run(depth,t1_seats);
      stage="aggregate";
      if (source=='G') summary.add(card,rules.no_progress_limit,depth);
      else print_card(card,id,rules_hash(rules));
    }
    if (summary.games) summary.print();
    return std::cin.eof() ? 0 : 1;
  } catch (const std::exception& error) {
    // Native diagnostics may encounter archival parser errors. Emit no private payload.
    std::cerr<<"D1 failed at "<<stage;
    const std::string_view issue=error.what();
    if (!private_input || issue=="ongoing tactical position has no referee move" ||
        issue=="unverified public history transition" ||
        issue=="public route and collision have no compatible identities") std::cerr<<" ("<<issue<<')';
    std::cerr<<'\n';
    return 1;
  }
}
