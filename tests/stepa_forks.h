// Frozen-player analysis. Only the referee uses actual-board endings as counterfactual labels.
struct StepModels {
  WModel base;
  SlotPrior prior;
  Model m1;
};

bool search_window(int ply) {return ply<160 && ply%48<4;}

struct FocalMove {
  size_t index;
  bool searched;
};

FocalMove focal_choice(const Observation& view,const PublicDecision& in,const SearchHistory& history,
    const PublicPrefix& shared,const Rules& rules,const StepModels& models,int arm,uint64_t search_salt,WStats& stats) {
  if (arm==2 && search_window(view.ply)) {
    const auto choice=w_select(view,in,history,shared,rules,models.base,models.prior,search_salt,2,false,stats);
    return {choice.move,choice.trained};
  }
  const auto p=w_forward(models.base,w_features(nonzero(in.board),rules.marshal_reveals_flag),in.action);
  return {w_best(p.pi),false};
}

int fork_score(Game g,Move first_move,const Rules& rules,const StepModels& models,int follower) {
  const int focal=g.state.to_move;
  g.apply(first_move,rules);
  while (g.state.result==Result::Ongoing && g.state.ply<400) {
    const auto in=g.input(rules,g.state.to_move);
    size_t index=0;
    if (follower==0)
      index=w_best(w_forward(models.base,w_features(nonzero(in.board),rules.marshal_reveals_flag),in.action).pi);
    else {
      const auto p=policy_prediction(models.m1.policy,in);
      index=size_t(std::max_element(p.begin(),p.end())-p.begin());
    }
    g.apply(in.legal[index],rules);
  }
  return points(g.state.result,focal);
}

using PairScore=std::array<int,2>;
PairScore both_forks(const Game& game,Move move,const Rules& rules,const StepModels& models) {
  return {fork_score(game,move,rules,models,0),fork_score(game,move,rules,models,1)};
}

bool joint_win(const PairScore& before,const PairScore& after) {
  return before[0]>=0 && before[1]>=0 && before[0]<2 && before[1]<2 && after==PairScore{2,2};
}

struct ProbeWorlds {
  std::vector<Game> search,held;
};

ProbeWorlds probe_worlds(const WTable& table,const PublicDecision& in,const Rules& rules,const StepModels& models,uint64_t salt) {
  const auto view=observe(table.game.state,table.game.state.to_move);
  const auto& history=table.seats[view.viewer];
  ProbeWorlds worlds{compatible_worlds(history,view,in,models.prior,rules,salt),{}};
  auto draws=compatible_worlds(history,view,in,models.prior,rules,mix_seed(salt,113209));
  for (auto& candidate:draws) {
    const auto identical=[&](const Game& other) {
      return std::equal(std::begin(other.state.rank_at),std::end(other.state.rank_at),std::begin(candidate.state.rank_at));
    };
    if (!identical(table.game) && std::none_of(worlds.search.begin(),worlds.search.end(),identical))
      worlds.held.push_back(std::move(candidate));
    if (worlds.held.size()==2) break;
  }
  return worlds;
}

void score_json(std::ostream& out,const PairScore& scores) {out<<'['<<scores[0]<<','<<scores[1]<<']';}

struct ForkInput {
  const WTable& table;
  const PublicDecision& in;
  const Rules& rules;
  const StepModels& models;
  const ProbeWorlds& worlds;
  WChoices picks;
  std::vector<PairScore> controls;
  size_t played;
};

void audit_alternative(const ForkInput& r,size_t i,const PairScore& original,std::ostream& out) {
  const auto move=r.in.legal[i];
  const bool nominated=std::find(r.picks.index.begin(),r.picks.index.end(),i)!=r.picks.index.end();
  const auto score=r.played==i?original:both_forks(r.table.game,move,r.rules,r.models);
  out<<"{\"from\":"<<int(move.from)<<",\"to\":"<<int(move.to)<<",\"in_k\":"<<nominated<<",\"score\":";
  score_json(out,score);
  out<<",\"held\":[";
  bool robust=r.controls.size()==2 && joint_win(original,score);
  if (joint_win(original,score)) for (size_t k=0;k<r.controls.size();++k) {
    const auto alt=both_forks(r.worlds.held[k],move,r.rules,r.models);
    if (k) out<<',';
    score_json(out,alt);
    robust=robust && joint_win(r.controls[k],alt);
  }
  int inserted=-1;
  if (robust && !nominated && search_window(r.table.game.state.ply)) {
    auto swapped=r.picks;
    swapped.index.back()=i;
    WStats scratch;
    const auto q=w_evaluate(r.worlds.search,r.table.shared,swapped,r.in,r.table.game.state.to_move,
                            r.rules,r.models.base,false,scratch);
    if (q.usable) inserted=int(swapped.index[w_best(q.learn)]==i);
  }
  out<<"],\"robust\":"<<robust<<",\"inserted_selected\":"<<inserted<<'}';
}

void audit_root(const WTable& table,const Rules& rules,const StepModels& models,int seed,
                FocalMove chosen,const PublicDecision& in,std::ostream& out) {
  const auto& state=table.game.state;
  const auto salt=mix_seed(seed,state.ply);
  const auto p=w_forward(models.base,w_features(nonzero(in.board),rules.marshal_reveals_flag),in.action);
  const auto worlds=probe_worlds(table,in,rules,models,salt);
  ForkInput r{table,in,rules,models,worlds,w_candidates(p.pi,salt),{},chosen.index};
  const auto move=in.legal[chosen.index];
  const auto baseline=both_forks(table.game,move,rules,models);
  out<<"{\"ply\":"<<state.ply<<",\"actor\":"<<state.to_move+0<<",\"chosen\":"<<chosen.index
     <<",\"scheduled\":"<<search_window(state.ply)<<",\"searched\":"<<chosen.searched<<",\"held_controls\":[";
  for (const auto& g:worlds.held) {
    if (!r.controls.empty()) out<<',';
    r.controls.push_back(both_forks(g,move,rules,models));score_json(out,r.controls.back());
  }
  out<<"],\"actions\":[";
  for (size_t i=0;i<in.legal.size();++i) {
    if (i) out<<',';
    audit_alternative(r,i,baseline,out);
  }
  out<<"]}\n";
}

State generated_start(int seed,const Rules& rules,uint64_t& hash) {
  Rng rng(seed);
  int8_t layout[kSeats][kPiecesPerSeat]{};
  for (auto& row:layout) generate_layout(row,rng);
  for (const auto& row:layout) for (int rank:row) hash=mix_seed(hash,rank+1);
  State initial;
  init_state(initial,layout,seed%4,rules);
  return initial;
}

void trace_forks(const Rules& rules,const StepModels& models,int seed,int team) {
  uint64_t opening=0,trace=0;
  WTable table(generated_start(seed,rules,opening));
  bool seen[2]{};
  WStats stats;
  const auto& st=table.game.state;
  while (st.result==Result::Ongoing && st.ply<400) {
    const int actor=st.to_move,ply=st.ply;
    const auto in=table.game.input(rules,actor);
    const bool focal=team_of(actor)==team;
    const auto choice=focal_choice(observe(st,actor),in,table.seats[actor],table.shared,rules,models,focal?2:0,mix_seed(seed,ply),stats);
    const int bin=ply>=72?1:0;
    if (focal && !seen[bin] && (bin?!search_window(ply):ply>=48 && ply<=51)) {
      audit_root(table,rules,models,seed,choice,in,std::cout);
      seen[bin]=true;
    }
    const auto move=in.legal[choice.index];
    trace=mix_seed(trace,unsigned(move.from)*kNodes+move.to);
    table.advance(move,rules);
  }
  std::cout<<"{\"trace\":\""<<trace<<"\",\"opening\":\""<<opening<<"\",\"score\":"<<points(st.result,team)
           <<",\"plies\":"<<st.ply<<"}\n";
}
