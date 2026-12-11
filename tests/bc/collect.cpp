#include "../../core/layout.h"
#include "../../private/v3_native/player.h"
#include "../../sim/decision.h"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <optional>
#include <tuple>

namespace {
using namespace jq;
constexpr auto full=IdentityVisibility::AllIdentities;
const auto heuristic=simulation_policy("heuristic-3-all");

struct Game {
  State state;
  std::vector<v3::Player> players;
  std::array<std::vector<PrivatePublicEvent>,kSeats> pending;

  Game(const State& opening,const Rules& rules) : state(opening) {
    const std::array<int,kSeats> order{0,3,2,1};
    for (int seat=0;seat<kSeats;++seat) players.emplace_back(PrivateSessionInit{seat,rules,order,1000});
  }

  Move choose(PrivateScoreAudit* audit=nullptr) {
    const auto seat=state.to_move;
    const auto view=observe(state,seat,full);
    auto& events=pending[seat];
    PrivateSession& session=players[seat];
    Move move;
    if (audit) {
      auto unrecorded=players[seat];
      move=session.explain(view,events,*audit);
      expect_value(move==unrecorded.choose(view,events),"BC recording changed move");
    } else move=session.choose(view,events);
    events.clear();
    return move;
  }

  StepInfo play(Move move,const Rules& rules) {
    expect_value(is_legal(state,move),"BC illegal native move");
    const auto event=step(state,move,rules);
    for (auto& events:pending)
      events.push_back({state.ply,event.seat,event.move,event.outcome,event.revealed_mask,
                        event.eliminated_mask,event.skipped_mask});
    return event;
  }
};

uint64_t family(const int8_t (&ranks)[kSeats][kPiecesPerSeat]) {
  std::array<int,kPiecesPerSeat> flipped{};
  for (int i=0;i<kPiecesPerSeat;++i) {
    const auto& n=Board::get().node(layout_slot_node(0,i));
    const auto mirror=Board::get().seat_node(0,n.r,4-n.c);
    for (int j=0;j<kPiecesPerSeat;++j)
      if (layout_slot_node(0,j)==mirror) flipped[i]=j;
  }
  std::string key(kPieces,'~');
  for (int shift=0;shift<kSeats;++shift) {
    for (const int direction:{1,-1}) {
      std::string image;
      for (int seat=0;seat<kSeats;++seat)
        for (int slot=0;slot<kPiecesPerSeat;++slot)
          image+=char('A'+ranks[(shift+direction*seat+4)%4][direction==1 ? slot : flipped[slot]]);
      key=std::min(key,image);
    }
  }
  return fnv1a(key.data(),key.size());
}

using Clock=std::chrono::steady_clock;
double elapsed(Clock::time_point start) {
  return std::chrono::duration<double>(Clock::now()-start).count();
}

bool big_capture(const Observation& view,Move move,const Rules& rules) {
  const int actor=view.turn,target=view.seat_at(move.to);
  return view.rank_at(move.from)>=Brigade && target>=0 && view.team(target)!=view.team(actor) &&
      resolve(view.rank_at(move.from),view.rank_at(move.to),rules)==Outcome::AttackerWins;
}

bool clean_capture(const Observation& view,Move move,const Rules& rules) {
  return view.seat_at(move.to)>=0 &&
      resolve(view.rank_at(move.from),view.rank_at(move.to),rules)==Outcome::AttackerWins;
}

struct Threats {
  int any=0,bomb=0,bigger=0,equal=0;
};

Threats threats(const Observation& board,int actor,int square,const Rules& rules) {
  Threats result;
  const int defender=board.rank_at(square);
  std::vector<Move> moves;
  for (int enemy=0;enemy<kSeats;++enemy) {
    if (board.team(enemy)==board.team(actor)) continue;
    gen_moves(board,enemy,moves);
    for (Move move:moves) {
      if (move.to!=square) continue;
      const int mask=1<<enemy;
      result.any|=mask;
      const int rank=board.rank_at(move.from);
      const auto collision=resolve(rank,defender,rules);
      if (rank==Bomb && collision==Outcome::BothRemoved) result.bomb|=mask;
      else if (rank>defender && collision==Outcome::AttackerWins) result.bigger|=mask;
      else if (rank==defender && collision==Outcome::BothRemoved) result.equal|=mask;
    }
  }
  return result;
}

struct Root {
  PrivateMoveScore capture;
  std::optional<PrivateMoveScore> alternative,second_capture;
  Threats landing;
  int origin,rank,target;
  char category() const {
    if (landing.bomb) return landing.bigger ? 'D' : 'B';
    if (landing.bigger) return 'C';
    return landing.equal ? 'E' : '-';
  }
  bool pairable() const { return category()!='-' && alternative.has_value(); }
};

double final_score(const PrivateMoveScore& item) { return item.static_score+0.58*item.terms[8]; }

bool ahead(const PrivateMoveScore& a,const PrivateMoveScore& b) {
  const double x=final_score(a),y=final_score(b);
  return x>y || (x==y && std::tie(a.move.from,a.move.to)<std::tie(b.move.from,b.move.to));
}

std::optional<Root> select(const State& state,Move move,const Rules& rules,const PrivateScoreAudit& audit) {
  const auto before=observe(state,state.to_move,full);
  if (!big_capture(before,move,rules) || audit.exclusion!=ScoreExclusion::None) return std::nullopt;
  const auto chosen=std::find_if(audit.ranking.begin(),audit.ranking.end(),
                                [&](const auto& row) {return row.move==move;});
  expect_value(chosen!=audit.ranking.end() && chosen->in_shortlist,"BC selected move missing");
  if (-chosen->terms[6]<=0) return std::nullopt;
  State after=state;
  expect_value(step(after,move,rules).outcome==Outcome::AttackerWins,"BC capture collision drift");
  expect_value(after.id_at[move.to]==state.id_at[move.from],"BC capturer did not survive");
  Threats landing;
  if (after.result==Result::Ongoing)
    landing=threats(observe(after,state.to_move,full),state.to_move,move.to,rules);
  Root root{*chosen,std::nullopt,std::nullopt,landing,threats(before,state.to_move,move.from,rules).any,
            before.rank_at(move.from),before.rank_at(move.to)};
  for (const auto& item:audit.ranking) {
    double sum=0;
    for (size_t i=0;i<8;++i) sum+=item.terms[i];
    expect_value(std::abs(sum-item.static_score)<1e-9 && std::isfinite(item.terms[8]),
                 "BC invalid score breakdown");
    if (before.seat_at(item.move.to)==kNone && (!root.alternative || ahead(item,*root.alternative)))
      root.alternative=item;
    if (!(item.move==move) && clean_capture(before,item.move,rules) &&
        (!root.second_capture || ahead(item,*root.second_capture))) root.second_capture=item;
  }
  return root;
}

void write_move(Move move) { std::cout<<'['<<int(move.from)<<','<<int(move.to)<<']'; }

void write_score(const PrivateMoveScore& score) {
  std::cout<<"{\"move\":";
  write_move(score.move);
  std::cout<<",\"static\":"<<score.static_score<<",\"final\":"<<final_score(score)
           <<",\"shortlist\":"<<score.in_shortlist<<",\"terms\":[";
  for (size_t j=0;j<score.terms.size();++j) std::cout<<(j ? "," : "")<<score.terms[j];
  std::cout<<"]}";
}

std::pair<Result,int> native_leg(Game game,Move forced,const Rules& rules) {
  game.play(forced,rules);
  while (game.state.result==Result::Ongoing) game.play(game.choose(),rules);
  return {game.state.result,game.state.ply};
}

std::pair<Result,int> heuristic_leg(State state,Move forced,const Rules& rules,uint64_t key) {
  std::array<Rng,kSeats> rng{Rng(mix_seed(key,1)),Rng(mix_seed(key,2)),Rng(mix_seed(key,3)),Rng(mix_seed(key,4))};
  step(state,forced,rules);
  while (state.result==Result::Ongoing) {
    const auto view=observe(state,state.to_move,full);
    Move move;
    expect_value(game_scorer(view,rules,heuristic,nullptr,nullptr,full).choose(rng[state.to_move],move) &&
                 is_legal(state,move),"BC illegal heuristic move");
    step(state,move,rules);
  }
  return {state.result,state.ply};
}

void write_leg(const std::pair<Result,int>& leg) {
  std::cout<<'['<<int(leg.first)<<','<<leg.second<<']';
}

void measure(const Game& game,const Root& root,const Rules& rules,int repeats,uint64_t seed,
             bool formal,bool retest=false) {
  const auto& state=game.state;
  std::cout<<"{\"ply\":"<<state.ply<<",\"actor\":"<<int(state.to_move)<<",\"rank\":"<<root.rank
           <<",\"target\":"<<root.target<<",\"class\":\""<<root.category()<<"\",\"origin\":"<<root.origin
           <<",\"landing_any\":"<<root.landing.any<<",\"bomb\":"<<root.landing.bomb
           <<",\"bigger\":"<<root.landing.bigger<<",\"equal\":"<<root.landing.equal<<",\"capture\":";
  write_score(root.capture);
  std::cout<<",\"alternative\":";
  if (root.alternative) write_score(*root.alternative);
  else std::cout<<"null";
  if (root.pairable()) {
    const auto capture=root.capture.move,alt=root.alternative->move;
    const auto start=Clock::now();
    if (!retest) {
      std::cout<<",\"v3\":[";
      write_leg(native_leg(game,capture,rules));
      std::cout<<',';
      write_leg(native_leg(game,alt,rules));
      std::cout<<']';
    }
    const auto native_seconds=elapsed(start);
    std::cout<<",\"heuristic\":[";
    const auto heuristic_start=Clock::now();
    for (int k=0;k<repeats;++k) {
      const auto key=mix_seed(mix_seed(seed,state.ply),k+1);
      std::cout<<(k ? ",[" : "[");
      write_leg(heuristic_leg(state,capture,rules,key));
      std::cout<<',';
      write_leg(heuristic_leg(state,alt,rules,key));
      std::cout<<']';
    }
    std::cout<<']';
    if (!formal && !retest)
      std::cout<<",\"native_seconds\":"<<native_seconds<<",\"heuristic_seconds\":"<<elapsed(heuristic_start);
    if (formal && root.second_capture) {
      std::cout<<",\"second_capture\":";
      write_score(*root.second_capture);
      const auto other=root.second_capture->move;
      std::cout<<",\"second_v3\":";
      write_leg(native_leg(game,other,rules));
      std::cout<<",\"second_heuristic\":[";
      for (int k=0;k<repeats;++k) {
        if (k) std::cout<<',';
        write_leg(heuristic_leg(state,other,rules,mix_seed(mix_seed(seed,state.ply),k+1)));
      }
      std::cout<<']';
    }
  }
  std::cout<<"}\n";
}

std::optional<Root> replay_root(const State& opening,const Rules& rules,const std::vector<Move>& moves,int ply) {
  Game game(opening,rules);
  for (int i=0;i<ply;++i) {
    const auto move=game.choose();
    expect_value(move==moves.at(i),"BC prefix replay drift");
    game.play(move,rules);
  }
  PrivateScoreAudit audit;
  const auto selected=game.choose(&audit);
  expect_value(selected==moves.at(ply),"BC root replay drift");
  return select(game.state,selected,rules,audit);
}

bool check_suffix(const State& opening,const Rules& rules,const std::vector<Move>& moves,int ply) {
  State state=opening;
  for (int i=0;i<=ply;++i) step(state,moves.at(i),rules);
  std::vector<Move> legal;
  legal_moves(state,legal);
  if (legal.size()<2) return false;
  auto changed=moves;
  changed.resize(static_cast<size_t>(ply)+2);
  changed.back()=legal.front()==moves.at(ply+1) ? legal.back() : legal.front();
  expect_value(!(changed.back()==moves.at(ply+1)),"BC suffix did not change");
  step(state,changed.back(),rules);
  while (state.result==Result::Ongoing) {
    legal_moves(state,legal);
    expect_value(!legal.empty(),"BC replacement suffix has no legal move");
    changed.push_back(legal.front());
    step(state,legal.front(),rules);
  }
  const auto a=replay_root(opening,rules,moves,ply),b=replay_root(opening,rules,changed,ply);
  expect_value(a && b && a->pairable() && b->pairable() && a->category()==b->category() &&
               a->origin==b->origin && a->landing.bomb==b->landing.bomb && a->landing.bigger==b->landing.bigger &&
               a->landing.equal==b->landing.equal && a->alternative->move==b->alternative->move,
               "BC selection depends on suffix");
  return true;
}

State start_game(const Rules& rules,uint64_t seed,int8_t (&ranks)[kSeats][kPiecesPerSeat]) {
  Rng rng(seed);
  for (auto& seat:ranks) generate_layout(seat,rng);
  State opening;
  init_state(opening,ranks,rules.random_first_seat ? int(rng.below(kSeats)) : 0,rules);
  return opening;
}

void retest_root(const Rules& rules,uint64_t seed,int repeats,int target,uint64_t stream) {
  int8_t ranks[kSeats][kPiecesPerSeat]{};
  Game game(start_game(rules,seed,ranks),rules);
  while (game.state.ply<target && game.state.result==Result::Ongoing) game.play(game.choose(),rules);
  expect_value(game.state.ply==target && game.state.result==Result::Ongoing,"BC retest root absent");
  PrivateScoreAudit audit;
  const auto move=game.choose(&audit);
  const auto root=select(game.state,move,rules,audit);
  expect_value(root && root->pairable(),"BC retest root no longer eligible");
  measure(game,*root,rules,repeats,mix_seed(stream,seed),false,true);
}

void write_ranks(const int8_t (&ranks)[kSeats][kPiecesPerSeat]) {
  std::cout<<",\"layout\":[";
  for (int seat=0;seat<kSeats;++seat) {
    std::cout<<(seat ? ",[" : "[");
    for (int slot=0;slot<kPiecesPerSeat;++slot) {
      if (slot) std::cout<<',';
      std::cout<<int(ranks[seat][slot]);
    }
    std::cout<<']';
  }
  std::cout<<']';
}

void run(const Rules& rules,uint64_t seed,int repeats,bool formal) {
  auto scan=Clock::now();
  double scan_seconds=0;
  int8_t ranks[kSeats][kPiecesPerSeat]{};
  const auto opening=start_game(rules,seed,ranks);
  Game game(opening,rules);
  std::vector<Move> moves,legal;
  std::vector<int> paired;
  std::array<int,5> excluded{};
  int big=0;
  while (game.state.result==Result::Ongoing) {
    const auto view=observe(game.state,game.state.to_move,full);
    gen_moves(view,view.turn,legal);
    const bool capture_possible=std::any_of(legal.begin(),legal.end(),
                                            [&](Move move) {return big_capture(view,move,rules);});
    PrivateScoreAudit audit;
    const auto move=game.choose(capture_possible ? &audit : nullptr);
    moves.push_back(move);
    if (big_capture(view,move,rules)) {
      ++big;
      ++excluded[static_cast<size_t>(audit.exclusion)];
      if (const auto root=select(game.state,move,rules,audit)) {
        if (root->pairable()) paired.push_back(view.ply);
        scan_seconds+=elapsed(scan);
        measure(game,*root,rules,repeats,seed,formal);
        scan=Clock::now();
      }
    }
    game.play(move,rules);
  }
  scan_seconds+=elapsed(scan);
  const bool suffix=std::any_of(paired.begin(),paired.end(),
                                [&](int ply) {return check_suffix(opening,rules,moves,ply);});
  std::cout<<"{\"family\":\""<<family(ranks)<<"\",\"first\":"<<int(opening.to_move)<<",\"big\":"<<big;
  if (formal) write_ranks(ranks);
  else std::cout<<",\"scan_seconds\":"<<scan_seconds;
  std::cout<<",\"suffix_test\":"<<suffix
           <<",\"result\":"<<int(game.state.result)<<",\"excluded\":[";
  for (size_t i=0;i<excluded.size();++i) std::cout<<(i ? "," : "")<<excluded[i];
  std::cout<<"],\"moves\":[";
  for (size_t i=0;i<moves.size();++i) {
    if (i) std::cout<<',';
    write_move(moves[i]);
  }
  std::cout<<"]}\n";
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc>=4 && argc<=6,"BC requires RULES SEED REPEATS [formal | PLY RETEST_SEED]");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error) && !rules.ccw && !rules.marshal_reveals_flag,
                 "BC requires the CW no-reveal profile");
    const int repeats=std::stoi(argv[3]);
    expect_value(repeats>1,"BC requires paired heuristic replicates");
    std::cout<<std::setprecision(17);
    const auto seed=std::stoull(argv[2]);
    if (argc==6) retest_root(rules,seed,repeats,std::stoi(argv[4]),std::stoull(argv[5]));
    else {
      expect_value(argc==4 || std::string(argv[4])=="formal","BC unknown mode");
      run(rules,seed,repeats,argc==5);
    }
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
