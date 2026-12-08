#include "../sim/arena_development_turn.h"
#include "../core/layout.h"
#include "single_rules_cases.h"

using namespace jq;

static State hidden_world(int rank) {
  auto s=single_case_state();
  s.to_move=1;
  s.ply=s.no_progress=0;
  place_single_case_piece(s,1,4,Engineer);
  place_single_case_piece(s,26,21,rank);
  return s;
}

static std::string draw_packet(State state, Move move, const Rules& rules,int episode) {
  single_case_check(is_legal(state,move),"missing fixed quiet move");
  const auto outcome=step(state,move,rules);
  single_case_check(state.result==Result::Ongoing && state.to_move==0,"wrong four-dark receiver");
  const auto d=seat_decision(state);
  return arena_development_turn(d,{arena_public_event(state.ply,outcome)},episode);
}

static void sampled_sequence(const Rules& rules) {
  Rng rng(109);
  int8_t layouts[kSeats][kPiecesPerSeat];
  for (auto& l:layouts) generate_layout(l,rng);
  State state;
  init_state(state,layouts,0,rules);
  std::vector<ArenaPublicEvent> events;
  for (int i=0;i<16;++i) {
    single_case_check(state.result==Result::Ongoing && state.ply==i,"development sequence ended early");
    const auto d=seat_decision(state);
    std::cout<<arena_development_turn(d,events,2)<<'\n';
    const auto move=d.actions[rng.below(static_cast<uint32_t>(d.actions.size()))];
    const auto event=step(state,move,rules);
    if (events.size()==8) events.erase(events.begin());
    events.push_back(arena_public_event(state.ply,event));
  }
}

int main() {
  try {
    const Rules rules;
    const auto a=hidden_world(Company),b=hidden_world(Marshal);
    std::vector<Move> moves;
    legal_moves(a,moves);
    const auto quiet=std::find_if(moves.begin(),moves.end(),[&](Move m){return a.seat_at[m.to]<0;});
    single_case_check(quiet!=moves.end() && state_hash(a)!=state_hash(b),"missing hidden pair");
    const auto pa=draw_packet(a,*quiet,rules,1),pb=draw_packet(b,*quiet,rules,1);
    single_case_check(pa==pb,"referee private state changed public turn card");
    auto visible=b;
    visible.rank_at[4]=visible.rank_of[1]=Engineer+1;
    const auto pc=draw_packet(visible,*quiet,rules,1);
    single_case_check(pb!=pc,"own identity change did not reach its actor");
    auto d=seat_decision(a);
    try {
      arena_development_turn(d,{arena_public_event(4,{})},1);
      return 3;
    } catch (const std::invalid_argument&) {}
    std::cout<<pa<<'\n'<<pb<<'\n'<<pc<<'\n';
    sampled_sequence(rules);
    return 0;
  } catch (const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
  }
}
