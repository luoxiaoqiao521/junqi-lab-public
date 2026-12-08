// Search receives one seat's filtered opening, current decision and verified public prefix.
struct SearchFrame {
  ArenaPublicEvent event;
  Observation after;
};

bool equal_event(const ArenaPublicEvent& a,const ArenaPublicEvent& b) {
  return a.ply==b.ply && a.actor==b.actor && a.from==b.from && a.to==b.to &&
         a.collision==b.collision && a.reveal==b.reveal && a.retired==b.retired && a.skipped==b.skipped;
}

Observation shared_view(Observation view) {
  for (int n=0;n<kNodes;++n) {
    const int seat=view.seat_at(n);
    if (seat<0 || !(view.revealed_flags&(1u<<seat)) || view.rank_at(n)!=Flag) view.ranks[n]=Unknown;
  }
  view.viewer=kNone;
  return view;
}

struct SearchHistory {
  Observation opening;
  OpeningMarks marks;
  PublicReplyHistory ledger;
  std::vector<SearchFrame> frames;
  explicit SearchHistory(const Observation& view)
      :opening(view),marks(view,true),ledger(shared_view(view),true,true) {
    expect_value(view.ply==0,"search requires a complete prefix");
  }

  void record(const Observation& next,const ArenaPublicEvent& event,const Rules& rules) {
    const auto& prior=frames.empty()?opening:frames.back().after;
    expect_value(next.viewer==opening.viewer && event.actor==prior.turn && event.ply==next.ply &&
                 next.ply==prior.ply+1 && event.from>=0 && event.from<kNodes && event.to>=0 &&
                 event.to<kNodes && event.collision>=0 && event.collision<=3,"bad filtered search event");
    const Move move{uint8_t(event.from),uint8_t(event.to)};
    const auto outcome=Outcome(event.collision);
    advance_contact_ranks(marks,prior,next,move,outcome,rules);
    ledger.advance(shared_view(prior),shared_view(next),move,outcome,rules);
    frames.push_back({event,next});
  }
};

// The game below is built only from a proposed assignment and the projected prefix.
std::optional<Game> replay_assumption(const SearchHistory& history,const std::array<int8_t,kNodes>& initial,const Rules& rules) {
    const auto& opening=history.opening;
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    for (int seat=0;seat<kSeats;++seat) {
      for (int slot=0;slot<kPiecesPerSeat;++slot) {
        const int node=layout_slot_node(seat,slot);
        if (initial[node]<Flag || initial[node]>=RankCount) return std::nullopt;
        layouts[seat][slot]=initial[node];
      }
      if (!valid_layout(layouts[seat])) return std::nullopt;
    }
    State assumed;
    init_state(assumed,layouts,opening.turn,rules);
    if (!same_observation(opening,observe(assumed,opening.viewer))) return std::nullopt;
    Game world(assumed);
    for (const auto& frame:history.frames) {
      const auto& event=frame.event;
      const Move move{uint8_t(event.from),uint8_t(event.to)};
      if (world.state.result!=Result::Ongoing || world.state.to_move!=event.actor ||
          !is_legal(world.state,move)) return std::nullopt;
      if (!equal_event(world.apply(move,rules),event) ||
          !same_observation(frame.after,observe(world.state,opening.viewer))) return std::nullopt;
    }
    return world;
  }

constexpr unsigned search_limit_ply=220;
constexpr size_t search_world_count=4;
constexpr size_t search_candidate_count=6;

int sample_opening_rank(unsigned allowed,const m2belief::RankProb& weights,Rng& rng) {
  float total=0.f;
  for (int rank=Flag;rank<RankCount;++rank) if (allowed&(1u<<rank))
    total+=weights[rank]*float(kRankCount[rank]);
  float sample=total*float(rng.below(1000000))*.000001f;
  int last=Unknown;
  for (int rank=Flag;rank<RankCount;++rank) if (allowed&(1u<<rank)) {
    sample-=weights[rank]*float(kRankCount[rank]);
    last=rank;
    if (sample<0.f) return rank;
  }
  return last;
}

std::vector<Game> compatible_worlds(const SearchHistory& history,const Observation& view,
     const PublicDecision& input,const SlotPrior& prior,const Rules& rules,uint64_t seed) {
  std::vector<Game> worlds;
  const auto support=history.ledger.opening_support(view,history.marks,history.opening);
  std::vector<int> unknown_slots;
  for (int node=0;node<kNodes;++node) if (support[node] && history.opening.seat_at(node)>=0 &&
                                        history.opening.rank_at(node)==Unknown)
    unknown_slots.push_back(node);
  if (unknown_slots.empty()) return worlds;
  Rng rng(seed);
  const std::array<unsigned,kNodes> no_current_pins{};
  for (int attempt=0;attempt<12 && worlds.size()<search_world_count;++attempt) {
    std::array<unsigned,kNodes> initial_pins{};
    const int node=unknown_slots[rng.below(uint32_t(unknown_slots.size()))];
    const auto& site=Board::get().node(node);
    const int rank=sample_opening_rank(support[node],prior[site.r*5+site.c],rng);
    if (rank<Flag) continue;
    initial_pins[node]=1u<<rank;
    std::array<int8_t,kNodes> ranks{};
    CaptureSearch work{96,&rng,&ranks};
    work.initial_pins=&initial_pins;
    if (history.ledger.solve_candidate(view,history.marks,history.opening,no_current_pins,work)
        !=CaptureCompatibility::Consistent) continue;
    auto world=replay_assumption(history,ranks,rules);
    if (!world || !same_observation(view,observe(world->state,view.viewer))) continue;
    const auto public_root=world->input(rules,view.viewer);
    expect_value(input.legal==public_root.legal && input.board==public_root.board &&
                 input.action==public_root.action,"reachable world changed the public root");
    if (std::any_of(worlds.begin(),worlds.end(),[&](const Game& old) {
      return std::equal(std::begin(old.state.rank_at),std::end(old.state.rank_at),std::begin(world->state.rank_at));
    })) continue;
    worlds.push_back(std::move(*world));
  }
  return worlds;
}

double leaf_score(Game world,Move move,const Rules& rules,int focal,const m2::Compact& value,bool with_value) {
  world.apply(move,rules);
  if (world.state.result!=Result::Ongoing) {
    const int settled=points(world.state.result,focal);
    return settled<0?.5:.5*settled;
  }
  if (!with_value) return .5;
  const auto leaf=world.input(rules,world.state.to_move);
  const auto p=value.predict(m2::summarize(nonzero(leaf.board)));
  return team_of(world.state.to_move)==team_of(focal)?p:1.-p;
}

struct SearchChoice {
  Move move;
  int worlds=0;
  bool shield=false, searched=false;
  uint64_t signature=0;
};

uint64_t fold_score(uint64_t signature,double score) {
  uint64_t bits=0;
  std::memcpy(&bits,&score,sizeof(bits));
  return mix_seed(signature,bits);
}

SearchChoice choose_search(const SeatDecision& root,const PublicDecision& input,
    const SearchHistory& history,const Rules& rules,const Tower& policy,const SlotPrior& prior,
    const m2::Compact& value,bool with_value,uint64_t seed) {
  expect_value(root.actions==input.legal,"search legal table differs from the public referee");
  const auto p=policy_prediction(policy,input);
  std::vector<size_t> order(p.size());
  std::iota(order.begin(),order.end(),0u);
  std::stable_sort(order.begin(),order.end(),[&](size_t i,size_t j) {return p[i]>p[j];});
  const Move fallback=input.legal[order.front()];
  const auto finish=public_flag_finish(root,fallback,rules);
  if (finish) return {*finish,0,true,false};
  if (order.size()<2 || unsigned(root.observation.ply)>=search_limit_ply) return {fallback};
  const int viewer=root.observation.viewer;
  const auto worlds=compatible_worlds(history,root.observation,input,prior,rules,seed);
  if (worlds.size()!=search_world_count) return {fallback,int(worlds.size()),false,true};
  std::array<double,search_world_count> ref{};
  uint64_t signature=0;
  for (size_t i=0;i<worlds.size();++i) {
    ref[i]=leaf_score(worlds[i],fallback,rules,viewer,value,with_value);
    signature=fold_score(signature,ref[i]);
  }
  Move best=fallback;
  double best_mean=.012;
  for (size_t a=1;a<std::min(order.size(),search_candidate_count);++a) {
    int favorable=0;
    double sum=0.,lower=1.;
    const auto move=input.legal[order[a]];
    for (size_t k=0;k<worlds.size();++k) {
      const double delta=leaf_score(worlds[k],move,rules,viewer,value,with_value)-ref[k];
      signature=fold_score(signature,delta);
      sum+=delta;
      favorable+=delta>0.;
      lower=std::min(lower,delta);
    }
    if (favorable>=3 && lower>=-.05 && sum/search_world_count>best_mean) {
      best=move;
      best_mean=sum/search_world_count;
    }
  }
  return {best,int(search_world_count),false,true,signature};
}
