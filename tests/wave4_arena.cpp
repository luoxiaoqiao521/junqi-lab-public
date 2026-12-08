#include <cstdlib>
#include <iostream>
#include "../sim/arena_protocol.h"

namespace {
using namespace jq;

void generated(const std::string& seed) {
  Rng rng(std::stoull(seed));
  for (int seat=0;seat<kSeats;++seat) {
    int8_t ranks[kPiecesPerSeat]{};
    generate_layout(ranks,rng);
    for (const auto rank:ranks) std::cout<<int(rank)<<' ';
    std::cout<<'\n';
  }
}

State opening(const char* path,const Rules& rules,int actor) {
  std::ifstream input(path);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  for (auto& seat:layouts) {
    for (auto& rank:seat) {
      int value=-1;
      if (!(input>>value) || value<Flag || value>=RankCount)
        throw std::runtime_error("invalid fixture opening rank");
      rank=int8_t(value);
    }
    if (!valid_layout(seat)) throw std::runtime_error("invalid fixture deployment");
  }
  if (!(input>>std::ws).eof()) throw std::runtime_error("extra fixture opening data");
  State state;
  init_state(state,layouts,actor,rules);
  return state;
}

void parity(State& state,const Rules& rules) {
  constexpr int samples=260;
  Rng rng(913450);
  for (int i=0;i<samples && state.result==Result::Ongoing;++i) {
    const auto decision=seat_decision(state);
    if (decision.actions.empty()) throw std::runtime_error("empty parity action list");
    const auto move=decision.actions[rng.below(uint32_t(decision.actions.size()))];
    const auto before=arena_development_turn(decision,{},1);
    const auto info=step(state,move,rules);
    std::cout<<"{\"turn\":"<<before<<",\"event\":";
    arena_event_json(std::cout,arena_public_event(state.ply,info));
    std::cout<<",\"next\":"<<int(state.to_move)<<",\"result\":"<<int(state.result)
             <<",\"quiet\":"<<state.no_progress<<",\"ranks\":[";
    for (int n=0;n<kNodes;++n) {
      if (n) std::cout<<',';
      std::cout<<int(state.rank_at[n]);
    }
    std::cout<<"]}"<<std::endl;
  }
}

void set_piece(State& state,int seat,int slot,int point,int rank) {
  const int id=seat*kPiecesPerSeat+slot;
  if (state.id_at[point]!=kNone) throw std::runtime_error("occupied edge fixture");
  state.id_at[point]=int8_t(id);
  state.seat_at[point]=int8_t(seat);
  state.rank_at[point]=int8_t(rank);
  state.rank_of[id]=int8_t(rank);
  state.node_of[id]=uint8_t(point);
  state.alive[id]=true;
  state.out[seat]=false;
}

void edges(const Rules& rules) {
  for (int fixture=0;fixture<5;++fixture) {
    State state{};
    for (int n=0;n<kNodes;++n) state.seat_at[n]=state.id_at[n]=state.rank_at[n]=kNone;
    for (int s=0;s<kSeats;++s) state.out[s]=true;
    set_piece(state,0,0,26,Flag);
    set_piece(state,1,0,56,Flag);
    const Move move=fixture==0?Move{51,56}:fixture==1?Move{0,4}:fixture==2?Move{21,26}:Move{0,1};
    set_piece(state,0,1,move.from,fixture<2?Bomb:Company);
    if (fixture==1) set_piece(state,1,1,move.to,Bomb);
    else if (fixture!=0) set_piece(state,1,1,50,Marshal);
    if (fixture==2) {
      state.id_at[26]=state.seat_at[26]=state.rank_at[26]=kNone;
      state.alive[0]=false;
      set_piece(state,0,0,28,Flag);
    }
    if (fixture==3) state.no_progress=rules.no_progress_limit-1;
    if (fixture==4) state.ply=rules.truncation_cap-1;
    if (!is_legal(state,move)) throw std::runtime_error("invalid targeted fixture move");
    const auto before=arena_development_turn(seat_decision(state),{},1);
    const auto info=step(state,move,rules);
    std::cout<<"{\"turn\":"<<before<<",\"event\":";
    arena_event_json(std::cout,arena_public_event(state.ply,info));
    std::cout<<",\"next\":"<<int(state.to_move)<<",\"result\":"<<int(state.result)
             <<",\"quiet\":"<<state.no_progress<<'}'<<std::endl;
  }
}
}

int main(int argc,char** argv) {
  try {
    if (argc==3 && std::string(argv[1])=="generate") {
      generated(argv[2]);
      return 0;
    }
    if (argc==3 && std::string(argv[1])=="arena-player") {
      arena_player(argv[2]);
      return 0;
    }
    if (argc!=7) throw std::runtime_error("invalid fixture arguments");
    const auto text=read_text(argv[2]);
    Rules rules;
    std::string error;
    if (!parse_rules(text,rules,error)) throw std::runtime_error(error);
    const int actor=std::stoi(argv[4]),episode=std::stoi(argv[5]);
    const std::string protocols=argv[6],mode=argv[1];
    if (actor<0 || actor>=kSeats || episode<1 || protocols.size()!=4 || protocols.find_first_not_of("12")!=std::string::npos)
      throw std::runtime_error("invalid fixture profile");
    auto state=opening(argv[3],rules,actor);
    arena_referee_init(state,rules,episode,text,protocols);
    if (mode=="parity") parity(state,rules);
    else if (mode=="edges") edges(rules);
    else if (mode=="match") arena_play(state,rules,episode);
    else throw std::runtime_error("unknown fixture kind");
    return 0;
  } catch (const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return EXIT_FAILURE;
  }
}
