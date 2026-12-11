#include "../../sim/arena_protocol.h"
#include "../../sim/private_player.h"
#include "../../sim/tactical_search.h"

namespace {
using namespace jq;

struct Counts {
  int roots=0, public_flags=0, proven=0, eligible=0, missed=0;
  int root_unknown=0, eligible_root_unknown=0, move_unknown=0;
  uint64_t nodes=0;
};

bool all_enemy_flags_known(Observation view,const PublicReplyHistory& history) {
  view.viewer=view.turn;
  const unsigned enemies=occupied_enemies(view);
  // A revealed flag is already public. For the others, use only public rank support.
  if ((enemies & ~view.revealed_flags)==0) return enemies!=0;
  const auto marks=history.public_support(view);
  std::array<int,kSeats> candidates{};
  for (int node=0;node<kNodes;++node) {
    const int owner=view.seat_at(node);
    if (owner>=0 && (enemies&(1u<<owner)) && (compatible_rank_mask(view,marks,node)&(1u<<Flag)))
      ++candidates[owner];
  }
  for (int seat=0;seat<kSeats;++seat)
    if ((enemies&(1u<<seat)) && !(view.revealed_flags&(1u<<seat)) && candidates[seat]!=1) return false;
  return enemies!=0;
}

void diagnose(const State& root,const State& child,Move move,const Rules& rules,
              const tactical::Limits& limits,bool known,Counts& counts) {
  ++counts.roots;
  counts.public_flags+=known;
  const int winner=team_of(root.to_move)==0 ? 1 : -1;
  const auto proof=tactical::analyze(root,rules,limits);
  counts.nodes+=proof.nodes;
  if (proof.value!=winner) {
    const bool unknown=proof.value==0 && proof.depth<limits.depth;
    counts.root_unknown+=unknown;
    counts.eligible_root_unknown+=known && unknown;
    return;
  }
  ++counts.proven;
  if (!known) return;
  ++counts.eligible;
  if (proof.move && *proof.move==move) return;
  const auto played=tactical::analyze(child,rules,{limits.depth-1,limits.nodes});
  counts.nodes+=played.nodes;
  if (played.value==winner) return;
  if (child.result==Result::Ongoing && played.value==0 && played.depth<limits.depth-1)
    ++counts.move_unknown;
  else
    ++counts.missed;
}

void play(uint64_t seed,const Rules& rules,tactical::Limits limits,int bucket_size) {
  Rng opening(seed);
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  uint64_t fingerprint=0;
  for (auto& layout:layouts) {
    generate_layout(layout,opening);
    for (const int rank:layout) fingerprint=mix_seed(fingerprint,rank+1);
  }
  State state;
  init_state(state,layouts,rules.random_first_seat ? int(opening.below(kSeats)) : 0,rules);
  PublicReplyHistory history(state,true,true);
  history.refine_live_opening();
  PrivatePlayers players(true,rules,true);
  std::vector<Counts> buckets;
  uint64_t trajectory=0;
  while (state.result==Result::Ongoing) {
    Move move;
    players.choose(observe(state,state.to_move),move);
    expect_value(is_legal(state,move),"native policy selected an illegal move");
    const State before=state;
    const bool known=all_enemy_flags_known(observe(before,kNone),history);
    const auto event=step(state,move,rules);
    players.observe({state.ply,event.seat,event.move,event.outcome,event.revealed_mask,
                     event.eliminated_mask,event.skipped_mask});
    history.advance_live(before,state,event,rules);
    const auto ply_bucket=static_cast<size_t>(before.ply/bucket_size);
    if (ply_bucket==buckets.size()) buckets.emplace_back();
    diagnose(before,state,move,rules,limits,known,buckets[ply_bucket]);
    const auto e=arena_public_event(state.ply,event);
    for (int field:{e.ply,e.actor,e.from,e.to,e.collision,e.reveal,e.retired,e.skipped})
      trajectory=mix_seed(trajectory,field);
  }
  std::cout<<"{\"seed\":"<<seed<<",\"opening\":\""<<fingerprint<<"\",\"trajectory\":\""<<trajectory
           <<"\",\"result\":"<<int(state.result)<<",\"plies\":"<<state.ply<<",\"buckets\":[";
  for (size_t i=0;i<buckets.size();++i) {
    if (i) std::cout<<',';
    const auto& c=buckets[i];
    std::cout<<'['<<c.roots<<','<<c.public_flags<<','<<c.proven<<','<<c.eligible<<','<<c.missed
             <<','<<c.root_unknown<<','<<c.eligible_root_unknown<<','<<c.move_unknown<<','<<c.nodes<<']';
  }
  std::cout<<"]}\n";
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==6,"diagnostic requires rules, seed, depth, nodes and ply bucket");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error) && !rules.ccw,"expected CW rules");
    const tactical::Limits limits{std::stoi(argv[3]),std::stoull(argv[4])};
    const int bucket=std::stoi(argv[5]);
    expect_value(limits.depth>0 && limits.nodes>0 && bucket>0,"invalid diagnostic limits");
    play(std::stoull(argv[2]),rules,limits,bucket);
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
