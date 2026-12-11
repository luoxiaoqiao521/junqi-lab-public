#include "../../core/layout.h"
#include "../../private/v3_native/player.h"
#include "../../sim/decision.h"
#include <algorithm>
#include <iomanip>
#include <iostream>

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
      expect_value(move==unrecorded.choose(view,events),"SA recording changed move");
    } else move=session.choose(view,events);
    events.clear();
    return move;
  }

  StepInfo play(Move move,const Rules& rules) {
    expect_value(is_legal(state,move),"SA illegal native move");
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

struct Leg {
  Result result;
  int ply,contact;
  void write() const { std::cout<<'['<<int(result)<<','<<ply<<','<<contact<<']'; }
};

void contact(int& bucket,const StepInfo& event,int offset,int actor) {
  if (offset<=4 && bucket==4 && event.outcome!=Outcome::Move) bucket=(actor-event.seat+4)%4;
}

Leg native_leg(Game game,Move forced,const Rules& rules) {
  const int root=game.state.ply,actor=game.state.to_move;
  int bucket=4;
  game.play(forced,rules);
  while (game.state.result==Result::Ongoing) {
    const auto event=game.play(game.choose(),rules);
    contact(bucket,event,game.state.ply-root-1,actor);
  }
  return {game.state.result,game.state.ply,bucket};
}

Leg heuristic_leg(State state,Move forced,const Rules& rules,uint64_t key) {
  std::array<Rng,kSeats> rng{Rng(mix_seed(key,1)),Rng(mix_seed(key,2)),Rng(mix_seed(key,3)),Rng(mix_seed(key,4))};
  const int root=state.ply,actor=state.to_move;
  int bucket=4;
  step(state,forced,rules);
  while (state.result==Result::Ongoing) {
    const auto view=observe(state,state.to_move,full);
    Move move;
    expect_value(game_scorer(view,rules,heuristic,nullptr,nullptr,full).choose(rng[state.to_move],move) &&
                 is_legal(state,move),"SA illegal heuristic move");
    const auto event=step(state,move,rules);
    contact(bucket,event,state.ply-root-1,actor);
  }
  return {state.result,state.ply,bucket};
}

void audit_root(const Game& game,Move selected,const Rules& rules,const PrivateScoreAudit& audit,
                int repeats,uint64_t key) {
  const auto& state=game.state;
  const auto& ranked=audit.ranking;
  std::vector<size_t> ids,extra;
  const auto old=std::find_if(ranked.begin(),ranked.end(),[&](const auto& row) {return row.move==selected;});
  expect_value(old!=ranked.end() && old->in_shortlist,"SA selected move missing from shortlist");
  ids.push_back(static_cast<size_t>(old-ranked.begin()));
  for (size_t i=0;i<ranked.size();++i) {
    const auto& row=ranked[i];
    double sum=0.0;
    for (size_t j=0;j<8;++j) sum+=row.terms[j];
    expect_value(std::abs(sum-row.static_score)<1e-9,"SA static score failed to reconstruct");
    if (i==ids.front()) continue;
    (ids.size()<5 ? ids : extra).push_back(i);
  }
  Rng rng(mix_seed(key,0));
  for (size_t i=0;i<2 && i<extra.size();++i) {
    std::swap(extra[i],extra[i+rng.below(static_cast<uint32_t>(extra.size()-i))]);
    ids.push_back(extra[i]);
  }
  std::cout<<"{\"ply\":"<<state.ply<<",\"actor\":"<<int(state.to_move)<<",\"legal\":"<<ranked.size()<<",\"candidates\":[";
  for (size_t i=0;i<ids.size();++i) {
    const auto& row=ranked[ids[i]];
    if (i) std::cout<<',';
    std::cout<<"{\"move\":["<<int(row.move.from)<<','<<int(row.move.to)<<"],\"static_rank\":"<<ids[i]
             <<",\"contact\":"<<(state.id_at[row.move.to]>=0)<<",\"in_shortlist\":"<<row.in_shortlist
             <<",\"static\":"<<row.static_score<<",\"terms\":[";
    for (size_t j=0;j<row.terms.size();++j) std::cout<<(j ? "," : "")<<row.terms[j];
    std::cout<<"],\"v3\":";
    native_leg(game,row.move,rules).write();
    std::cout<<",\"heuristic\":[";
    for (int k=0;k<repeats;++k) {
      if (k) std::cout<<',';
      heuristic_leg(state,row.move,rules,mix_seed(key,k+1)).write();
    }
    std::cout<<"]}";
  }
  std::cout<<"]}\n";
}

void run(const Rules& rules,uint64_t seed,int repeats) {
  int8_t ranks[kSeats][kPiecesPerSeat]{};
  Rng rng(seed);
  for (auto& seat:ranks) generate_layout(seat,rng);
  State opening;
  const int first=rules.random_first_seat ? int(rng.below(kSeats)) : 0;
  init_state(opening,ranks,first,rules);
  Game prefix(opening,rules);
  std::vector<Move> moves;
  while (prefix.state.result==Result::Ongoing) {
    moves.push_back(prefix.choose());
    prefix.play(moves.back(),rules);
  }
  Game game(opening,rules);
  std::array<int,5> excluded{};
  int audited=0;
  const int length=static_cast<int>(moves.size());
  for (int half=0;half<2;++half) {
    const int end=length*(half+1)/2,begin=length*half/2;
    if (end==begin) continue;
    const int target=begin+int(rng.below(static_cast<uint32_t>(end-begin)));
    bool done=false;
    while (game.state.ply<end) {
      const int ply=game.state.ply;
      PrivateScoreAudit audit;
      const auto move=game.choose(!done && ply>=target ? &audit : nullptr);
      expect_value(move==moves[ply],"SA replay prefix drift");
      if (!done && ply>=target) {
        if (audit.exclusion==ScoreExclusion::None) {
          audit_root(game,move,rules,audit,repeats,mix_seed(seed,ply));
          done=true;
          ++audited;
        } else ++excluded[static_cast<size_t>(audit.exclusion)];
      }
      game.play(move,rules);
    }
  }
  std::cout<<"{\"family\":\""<<family(ranks)<<"\",\"first\":"<<first<<",\"audited\":"<<audited
           <<",\"excluded\":["<<excluded[1]<<','<<excluded[2]<<','<<excluded[3]<<','<<excluded[4]<<"]}\n";
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==4,"SA requires RULES SEED REPEATS");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error) && !rules.ccw && !rules.marshal_reveals_flag,
                 "SA requires the CW no-reveal profile");
    const int repeats=std::stoi(argv[3]);
    expect_value(repeats>1,"SA requires paired heuristic replicates");
    std::cout<<std::setprecision(17);
    run(rules,std::stoull(argv[2]),repeats);
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
