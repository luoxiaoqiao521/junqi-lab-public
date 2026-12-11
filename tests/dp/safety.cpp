#ifdef _MSC_VER
#pragma warning(push)
#pragma warning(disable:4715) // The imported main has an implicit return only under its original name.
#endif
#define main native_isolation_entry
#include "../v3n/isolation.cpp"
#undef main
#ifdef _MSC_VER
#pragma warning(pop)
#endif
#include "../../sim/dark_proof.h"

namespace {
using dark_proof::Branch;
using dark_proof::Position;

bool fits(const State& world,const Position& pos) {
  for (int node=0;node<kNodes;++node) {
    if (world.seat_at[node]!=pos.owners[node]) return false;
    if (world.seat_at[node]>=0 && !(pos.ranks[node]&(1u<<world.rank_at[node]))) return false;
  }
  return true;
}

bool matches(const Branch& branch,const State& state,const StepInfo& event) {
  if (branch.result!=state.result || branch.outcome!=event.outcome || branch.skipped!=event.skipped_mask ||
      branch.retired!=event.eliminated_mask || branch.pos.actor!=state.to_move || branch.pos.quiet!=state.no_progress ||
      !std::equal(branch.pos.owners.begin(),branch.pos.owners.end(),state.seat_at)) return false;
  const auto seen=observe(state,kNone);
  if (seen.revealed_flags!=branch.pos.revealed) return false;
  for (int node=0;node<kNodes;++node) {
    const int seat=seen.seat_at(node);
    if (seat>=0 && (event.revealed_mask&(1u<<seat)) && seen.rank_at(node)==Flag &&
        branch.new_flags[seat]!=node) return false;
  }
  return true;
}

bool execute(const State& state,const Position& pos,int remaining,const Rules& rules,int focal,
             const dark_proof::Certificate& certificate) {
  const Result win=team_of(focal)==0 ? Result::Team0Wins : Result::Team1Wins;
  if (state.result!=Result::Ongoing) return state.result==win;
  if (!remaining || !fits(state,pos)) return false;
  const bool ours=state.to_move==focal;
  const auto view=dark_proof::representative(pos,false);
  const auto low=visible_terminal_board(view), high=visible_terminal_board(dark_proof::representative(pos,true));
  if (!low || !high) return false;
  std::vector<Move> replies;
  legal_moves(state,replies);
  if (ours) {
    const auto move=certificate.our_moves.find({pos,remaining});
    if (move==certificate.our_moves.end() || std::find(replies.begin(),replies.end(),move->second)==replies.end())
      return false;
    replies={move->second};
  }
  if (replies.empty()) return false;
  const auto actions=dark_proof::actions(pos,view,ours,remaining);
  dark_proof::Work budget{{remaining,25000,std::chrono::milliseconds(0)}, {}};
  for (const auto move:replies) {
    auto after=state;
    const auto event=step(after,move,rules);
    if (after.result==win) continue;
    if (after.result!=Result::Ongoing) return false;
    const auto action=std::find_if(actions.begin(),actions.end(),[&](auto item){return item.move==move;});
    if (action==actions.end()) return false;
    const auto next=dark_proof::branches(pos,rules,*action,*low,*high,budget);
    const auto observed=std::find_if(next.begin(),next.end(),[&](const Branch& child){return matches(child,after,event);});
    if (observed==next.end() || !execute(after,observed->pos,remaining-1,rules,focal,certificate)) return false;
  }
  return true;
}

struct Samples { int proofs=0, worlds=0, distinct=0, truth_wins=0; };

std::optional<State> replay_world(const std::array<int8_t,kNodes>& opening,const Rules& rules,const Game& game,
                                  const std::vector<Observation>& public_prefix) {
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  for (int seat=0;seat<kSeats;++seat)
    for (int piece=0;piece<kPiecesPerSeat;++piece)
      layouts[seat][piece]=opening[layout_slot_node(seat,piece)];
  State state;
  init_state(state,layouts,game.first,rules);
  for (size_t ply=1;ply<public_prefix.size();++ply) {
    const auto& expected=game.events[ply-1];
    if (state.result!=Result::Ongoing || state.to_move!=expected.actor || !is_legal(state,expected.move)) return {};
    const auto event=step(state,expected.move,rules);
    if (!same_event(expected,public_event(state,event)) || !same_observation(observe(state,kNone),public_prefix[ply]))
      return {};
  }
  return state;
}

void sample(const State& state,const PublicReplyHistory& history,const Observation& view,const Rules& rules,
            const dark_proof::Proof& proof,uint64_t game_seed,Samples& tally,const Game& game,
            const State& first,const std::vector<Observation>& public_prefix) {
  const auto pos=dark_proof::position(view,history.public_support(view));
  ++tally.proofs;
  expect_value(execute(state,pos,proof.depth,rules,view.viewer,proof.certificate),"DP certificate failed on referee state");
  ++tally.truth_wins;
  Rng rng(mix_seed(game_seed,state.ply));
  const auto opening=observe(first,view.viewer);
  std::array<unsigned,kNodes> pins{};
  int worlds=0;
  for (unsigned attempt=0;attempt<128 && worlds<3;++attempt) {
    std::array<int8_t,kNodes> assignment{};
    CaptureSearch work{25000,&rng,&assignment};
    if (history.solve_candidate(view,history.marks(),opening,pins,work)!=CaptureCompatibility::Consistent) continue;
    const auto world=replay_world(assignment,rules,game,public_prefix);
    if (!world || !same_observation(observe(*world,view.viewer),view)) continue;
    expect_value(execute(*world,pos,proof.depth,rules,view.viewer,proof.certificate),
                 "DP certificate lost against an exhaustive full-information reply");
    ++worlds;
    ++tally.worlds;
    tally.distinct+=!std::equal(std::begin(world->rank_at),std::end(world->rank_at),state.rank_at);
  }
  expect_value(worlds==3,"DP compatible world quota unavailable");
}

void sampled_game(const Game& game,uint64_t seed,const Rules& rules,dark_proof::Limits limits) {
  State state;
  init_state(state,game.layouts,game.first,rules);
  const State first=state;
  std::vector<Observation> public_prefix{observe(state,kNone)};
  PublicReplyHistory history(state,true,true);
  history.refine_live_opening();
  Samples tally;
  for (const auto& expected:game.events) {
    const auto view=observe(state,state.to_move);
    const auto proof=dark_proof::pick(view,history,rules,limits);
    if (proof.move) sample(state,history,view,rules,proof,seed,tally,game,first,public_prefix);
    const auto prior=state;
    const auto event=step(state,expected.move,rules);
    expect_value(same_event(expected,public_event(state,event)),"DP sampled prefix differs from the native prefix");
    history.advance_live(prior,state,event,rules);
    public_prefix.push_back(observe(state,kNone));
  }
  std::cout<<"{\"seed\":"<<seed<<",\"proofs\":"<<tally.proofs<<",\"sampled_wins\":"<<tally.worlds
           <<",\"sampled_different_from_truth\":"<<tally.distinct<<",\"truth_wins\":"<<tally.truth_wins<<"}\n";
}

int proof_swap(const Game& game,int focal,const Rules& rules,dark_proof::Limits limits) {
  auto switched=game;
  swap_hidden(switched,focal,rules);
  State left,right;
  init_state(left,game.layouts,game.first,rules);
  init_state(right,switched.layouts,switched.first,rules);
  expect_value(state_hash(left)!=state_hash(right),"DP swap changed no referee truth");
  PublicReplyHistory h(left,true,true), k(right,true,true);
  h.refine_live_opening(); k.refine_live_opening();
  const PrivateSessionInit init{focal,rules,{0,next_seat(0,rules),2,next_seat(2,rules)},1000};
  auto a=make_private_session(init), b=make_private_session(init);
  std::vector<PrivatePublicEvent> pending;
  int proofs=0;
  limits.time=std::chrono::milliseconds(0);
  for (const auto& expected:game.events) {
    if (expected.actor==focal) {
      const auto u=observe(left,focal), v=observe(right,focal);
      expect_value(same_observation(u,v),"DP public input differs after a hidden swap");
      const auto m=a->choose(u,pending), n=b->choose(v,pending);
      expect_value(m==expected.move && n==m,"DP native fallback differs on fixed history");
      const auto first=dark_proof::pick(u,h,rules,limits), second=dark_proof::pick(v,k,rules,limits);
      expect_value(first.move==second.move && first.nodes==second.nodes && first.budget==second.budget,
                   "DP certificate differs on fixed visible history");
      proofs+=bool(first.move);
      pending.clear();
    }
    const auto pre_left=left, pre_right=right;
    expect_value(is_legal(left,expected.move) && is_legal(right,expected.move),"DP paired prefix move is illegal");
    const auto l=step(left,expected.move,rules), r=step(right,expected.move,rules);
    expect_value(same_event(expected,public_event(left,l)) && same_event(expected,public_event(right,r)),
                 "DP swapped referee event differs");
    h.advance_live(pre_left,left,l,rules);
    k.advance_live(pre_right,right,r,rules);
    pending.push_back(expected);
  }
  return proofs;
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==5,"DP safety needs rules, seed, config, sample or swap");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error) && !rules.ccw,"DP safety requires CW rules");
    const auto seed=std::stoull(argv[2]);
    const auto limits=dark_proof::load_limits(argv[3]);
    std::vector<double> times;
    const std::string_view mode=argv[4];
    if (mode=="sample") sampled_game(reference(seed,rules,times),seed,rules,limits);
    else {
      const bool targeted=mode=="swap-positive";
      expect_value(targeted || mode=="swap","unknown DP safety mode");
      const int cases=targeted ? 4 : 16;
      int proofs=0;
      for (int i=0;i<cases;++i) proofs+=proof_swap(reference(seed+(targeted ? 0 : i),rules,times),i%kSeats,rules,limits);
      expect_value(!targeted || proofs>0,"DP targeted swap did not engage the prover");
      std::cout<<"{\"isolation\":"<<cases<<",\"proven_turns\":"<<proofs<<"}\n";
    }
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
