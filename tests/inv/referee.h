#pragma once
#include "../full_information_fixtures.h"
#include "../../sim/log.h"
#include "../selfplay_elimination_cases.h"

namespace inv {
using namespace c5;

void check_removed(const State& before, const State& after, const StepInfo& step) {
  std::array<bool,kPieces> removed{};
  const int attacker=before.id_at[step.move.from], defender=before.id_at[step.move.to];
  expect_value((step.outcome==Outcome::Move)==(defender==kNone),"collision presence mismatch");
  if (step.outcome==Outcome::DefenderWins || step.outcome==Outcome::BothRemoved) removed[attacker]=true;
  if (step.outcome==Outcome::AttackerWins || step.outcome==Outcome::BothRemoved) removed[defender]=true;
  for (int seat=0;seat<kSeats;++seat) {
    const bool eliminated=(step.eliminated_mask&(1u<<seat))!=0;
    expect_value(eliminated==(!before.out[seat] && after.out[seat]) &&
                 eliminated==(step.exit_reason[seat]!=ExitReason::None),"unreported elimination");
    if (eliminated)
      for (int id=seat*kPiecesPerSeat;id<(seat+1)*kPiecesPerSeat;++id)
        if (before.alive[id]) removed[id]=true;
  }
  for (int id=0;id<kPieces;++id)
    expect_value(after.alive[id]==(before.alive[id] && !removed[id]),"unexplained live piece change");
}

void inspect_step(const State& root,Move move,const Rules& rules) {
  const int target=root.id_at[move.to];
  expect_value(target==kNone || team_of(target/kPiecesPerSeat)!=team_of(root.to_move),"mover can enter allied occupied node");
  auto after=root;
  const auto event=step(after,move,rules);
  check_removed(root,after,event);
  bool captured=event.outcome==Outcome::BothRemoved || event.outcome==Outcome::AttackerWins;
  const bool reset=target!=kNone && (!rules.reset_on_capture_only || captured);
  expect_value(after.no_progress==(reset ? 0 : root.no_progress+1) && after.ply==root.ply+1,"clock changed unexpectedly");
  if (captured && root.rank_of[target]==Flag) expect_value(after.out[target/kPiecesPerSeat],"captured flag did not eliminate");
  const bool lost0=after.out[0] && after.out[2], lost1=after.out[1] && after.out[3];
  if (lost0 && lost1) expect_value(after.result==Result::Truncated,"simultaneous exit did not truncate");
  else if (lost0 || lost1)
    expect_value(after.result==(lost0 ? Result::Team1Wins : Result::Team0Wins),"team settlement mismatch");
  if (!lost0 && !lost1) {
    expect_value(after.result!=Result::Team0Wins && after.result!=Result::Team1Wins,"winner without an eliminated team");
    if (after.no_progress>=rules.no_progress_limit)
      expect_value(after.result==Result::Draw,"quiet cap did not yield a draw");
  }
  if (after.result==Result::Ongoing) {
    unsigned skipped=0;
    int seat=root.to_move;
    for (int visit=0;visit<kSeats;++visit) {
      seat=(seat+(rules.ccw ? 1 : 3))%kSeats;
      if (after.out[seat]) continue;
      std::vector<Move> available;
      gen_moves(StateView{after},seat,available);
      if (!available.empty()) break;
      skipped|=1u<<seat;
    }
    expect_value(seat==after.to_move && skipped==event.skipped_mask,"rotation or skip mismatch");
  }
}

void print_root(const State& root,Move move) {
  std::cerr<<"actor="<<int(root.to_move)<<" quiet="<<root.no_progress
           <<" move="<<int(move.from)<<","<<int(move.to)<<" pieces=";
  for (int n=0;n<kNodes;++n) if (root.id_at[n]!=kNone)
    std::cerr<<n<<":"<<int(root.seat_at[n])<<":"<<int(root.rank_at[n])<<" ";
  std::cerr<<"\n";
}

State shrink_step(State root,Move move,const Rules& rules,const std::string& failure) {
  bool shrunk;
  do {
    shrunk=false;
    for (int node=0;node<kNodes;++node) {
      const int id=root.id_at[node];
      if (id==kNone || node==move.from || node==move.to || root.rank_at[node]==Flag) continue;
      auto smaller=root;
      smaller.alive[id]=false;
      smaller.id_at[node]=smaller.seat_at[node]=kNone;
      smaller.rank_at[node]=Unknown;
      if (!is_legal(smaller,move)) continue;
      try {
        inspect_step(smaller,move,rules);
      } catch (const std::exception& error) {
        if (error.what()==failure) {
          root=smaller;
          shrunk=true;
        }
      }
    }
  } while (shrunk);
  return root;
}

void checked_step(const State& root,Move move,const Rules& rules) {
  try {
    inspect_step(root,move,rules);
  } catch (const std::exception& error) {
    print_root(shrink_step(root,move,rules,error.what()),move);
    throw;
  }
}

int exhaust_contacts(Rules rules) {
  int checked=0;
  for (int own=0;own<kSeats;++own) {
    const int enemy=(own+1)%kSeats;
    for (int attacker=Bomb;attacker<RankCount;++attacker)
      for (int defender=Mine;defender<RankCount;++defender) {
        auto root=two_flags(own);
        put(root,own,1,point(enemy,4,0),attacker);
        put(root,own,2,point(own,1,1),Platoon);
        put(root,enemy,1,point(enemy,4,1),defender);
        put(root,enemy,2,point(enemy,0,3),Company);
        for (unsigned variant=0;variant<4;++variant) {
          rules.ccw=(variant&1)!=0;
          rules.reset_on_capture_only=(variant&2)!=0;
          root.no_progress=rules.no_progress_limit-1;
          std::vector<Move> moves;
          legal_moves(root,moves);
          for (const auto move:moves) {
            checked_step(root,move,rules);
            ++checked;
          }
        }
      }
  }
  return checked;
}

void hold(const State& root) {
  const auto view=observe(root,root.to_move);
  for (int node=0;node<kNodes;++node) {
    const auto seat=root.seat_at[node];
    if (seat!=kNone && seat!=root.to_move) {
      const bool public_flag=root.flag_revealed[seat] && root.rank_at[node]==Flag;
      expect_value(view.rank_at(node)==(public_flag ? Flag : Unknown),"incorrect non-actor identity projection");
    }
  }
  auto swapped=root;
  for (int seat=0;seat<kSeats;++seat) {
    if (seat==root.to_move || !root.alive[seat*25+1] || !root.alive[seat*25+2]) continue;
    const int a=seat*25+1,b=seat*25+2;
    std::swap(swapped.rank_of[a],swapped.rank_of[b]);
    std::swap(swapped.rank_at[swapped.node_of[a]],swapped.rank_at[swapped.node_of[b]]);
    expect_value(same_observation(view,observe(swapped,root.to_move)),"hidden exchange changes input");
    return;
  }
}

State small_board(unsigned index,Rng& rng,const Rules& rules) {
  auto root=empty_position();
  root.to_move=static_cast<int8_t>(index%kSeats);
  root.no_progress=index%2==0 ? rules.no_progress_limit-1 : 0;
  const int required_enemy=(root.to_move+1)%kSeats;
  for (int seat=0;seat<kSeats;++seat) {
    if (seat!=root.to_move && seat!=required_enemy && rng.below(3)==0) continue;
    put(root,seat,0,point(seat,5,1),Flag);
    for (int slot=1;slot<3;++slot) {
      int node;
      do { node=static_cast<int>(rng.below(kNodes)); }
      while (root.id_at[node]!=kNone || Board::get().node(node).kind==NodeKind::HQ);
      put(root,seat,slot,node,slot==1 ? Engineer : Brigade);
    }
  }
  return root;
}

std::string event_bytes(State root,const Rules& rules,uint64_t seed) {
  Rng rng(seed);
  std::string log=frame_json(root,nullptr);
  std::vector<Move> moves;
  for (int i=0;i<3 && root.result==Result::Ongoing;++i) {
    legal_moves(root,moves);
    if (moves.empty()) throw std::runtime_error("synthetic replay root has no move");
    const auto info=step(root,moves[rng.below(static_cast<uint32_t>(moves.size()))],rules);
    log+=frame_json(root,&info,IdentityVisibility::OwnAndPublic,true);
  }
  return log;
}

void retirement(const Rules& rules) {
  auto root=selfplay_fixture();
  put(root,0,1,23,Bomb);
  put(root,1,1,30,Brigade);
  const Move home{23,28};
  expect_value(is_legal(root,home),"retirement move illegal");
  auto after=root;
  const auto event=step(after,home,rules);
  expect_value(event.outcome==Outcome::Move && event.exit_reason[0]==ExitReason::MovablePiecesExhausted &&
               event.eliminated_mask==1 && after.alive[25] && after.alive[26],"retirement control");
  check_removed(root,after,event);
  auto legacy=rules;
  legacy.eliminate_exhausted_movers=false;
  legacy.check_involved_no_move=true;
  after=root;
  const auto old=step(after,home,legacy);
  expect_value(old.exit_reason[0]==ExitReason::NoLegalMove,"no-legal-move retirement control");
  check_removed(root,after,old);
}

void random_referee(Rules rules,unsigned cases) {
  Rng rng(4103);
  int count=0;
  for (unsigned i=0;i<cases;++i) {
    auto state=small_board(i,rng,rules);
    state.flag_revealed[(state.to_move+1)%kSeats]=i%4==0;
    rules.ccw=i%2!=0;
    rules.reset_on_capture_only=i%3==0;
    std::vector<Move> moves;
    legal_moves(state,moves);
    expect_value(!moves.empty(),"random root omitted actor moves");
    const Move sample=moves[rng.below(static_cast<uint32_t>(moves.size()))];
    checked_step(state,sample,rules);
    hold(state);
    const auto seed=rng.next();
    expect_value(event_bytes(state,rules,seed)==event_bytes(state,rules,seed),"synthetic replay changed bytes");
    ++count;
  }
  std::cout<<"PASS random referee, observation and replay seed=4103 cases="<<count<<"\n";
}

}
