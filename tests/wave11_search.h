// A bounded information-set comparison. Each completed leaf gets the same budget in both search arms.
struct WStats {
  int attempts=0,complete=0,changed=0,held=0,flips=0,probe=0,ally=0,ally_match=0,ally_illegal=0;
  int quiet_extensions=0,enemy_replies=0,replies_changed=0,reply_tests=0,terminal=0;
  double posterior_s=0.,search_s=0.,fusion_gap=0.;
};

size_t w_best(const std::vector<float>& p) {
  return size_t(std::max_element(p.begin(),p.end())-p.begin());
}

WPredict w_prediction(const Game& game,const WModel& m,const Rules& rules,PublicDecision& input) {
  input=game.input(rules,game.state.to_move);
  return w_forward(m,w_features(nonzero(input.board),rules.marshal_reveals_flag),input.action);
}

std::optional<Move> w_proxy(const Observation& projected,const PublicPrefix& common,const Rules& rules,const WModel& m) {
  auto view=projected;
  expect_value(view.viewer==kNone,"partner proxy received private cards");
  view.viewer=view.turn;
  for (int node=0;node<kNodes;++node) {
    if (view.seat_at(node)!=view.turn || view.rank_at(node)!=Unknown) continue;
    const auto allowed=all_evidence_ranks & ~common.history().excluded[node];
    // Abstain on pieces which could be immobile. The hypothetical legal set is built here.
    if (allowed&((1u<<Flag)|(1u<<Mine))) view.ranks[node]=Mine;
    else if (allowed==(1u<<Engineer)) view.ranks[node]=Engineer;
    else {
      for (int r=Platoon;r>=Bomb;--r) if (allowed&(1u<<r)) {view.ranks[node]=int8_t(r);break;}
      if (view.ranks[node]==Unknown) for (int r=Company;r<RankCount;++r)
        if (allowed&(1u<<r)) {view.ranks[node]=int8_t(r);break;}
    }
  }
  const auto in=encode_public_decision(view,common.history(),rules.ccw,PublicEncoding::TargetContext);
  if (in.legal.empty()) return std::nullopt;
  return in.legal[w_best(w_forward(m,w_features(nonzero(in.board),rules.marshal_reveals_flag),in.action).pi)];
}

void w_apply(Game& g,PublicPrefix& common,Move move,const Rules& rules) {
  const auto before=observe(g.state,kNone);
  const auto e=g.apply(move,rules);
  common.advance(before,observe(g.state,kNone),move,Outcome(e.collision),uint8_t(e.skipped),uint8_t(e.retired),rules);
}

struct WLeaf {float fixed=.5f,learn=.5f;bool valid=true;};

WLeaf w_leaf(Game g,PublicPrefix common,Move root,int focal,const Rules& rules,const WModel& m,
             bool alternative,WStats& stats) {
  w_apply(g,common,root,rules);
  bool enemy_replied=false;
  for (int depth=0;depth<3 && g.state.result==Result::Ongoing;++depth) {
    const int actor=g.state.to_move;
    PublicDecision in;
    const auto pred=w_prediction(g,m,rules,in);
    size_t best=w_best(pred.pi);
    if (alternative && !enemy_replied && team_of(actor)!=team_of(focal) && pred.pi.size()>1) {
      auto second=pred.pi;
      second[best]=-1.f;best=w_best(second);
    }
    Move reply=in.legal[best];
    if (actor==(focal^2)) {
      const auto ally=w_proxy(observe(g.state,kNone),common,rules,m);
      ++stats.ally;
      if (!ally || std::find(in.legal.begin(),in.legal.end(),*ally)==in.legal.end()) {
        ++stats.ally_illegal;return {.5f,.5f,false};
      }
      stats.ally_match+=reply==*ally;
      reply=*ally;
    }
    if (enemy_replied) {
      if (g.state.seat_at[reply.to]<0) break;
      ++stats.quiet_extensions;
    } else if (team_of(actor)!=team_of(focal)) {
      ++stats.enemy_replies;enemy_replied=true;
    }
    w_apply(g,common,reply,rules);
  }
  if (g.state.result!=Result::Ongoing) {
    const int score=points(g.state.result,focal);
    if (score<0) return {.5f,.5f,false};
    ++stats.terminal;
    return {.5f*score,.5f*score,true};
  }
  if (!enemy_replied) return {.5f,.5f,false};
  PublicDecision in;
  const auto p=w_prediction(g,m,rules,in).wdl;
  const float value=p[2]+.5f*p[1];
  return {.5f,team_of(g.state.to_move)==team_of(focal)?value:1.f-value,true};
}

struct WChoices {
  std::vector<size_t> index;
  std::vector<float> prior;
};

WChoices w_candidates(const std::vector<float>& pi,uint64_t seed) {
  std::vector<size_t> rank(pi.size());
  std::iota(rank.begin(),rank.end(),size_t(0));
  std::stable_sort(rank.begin(),rank.end(),[&](size_t i,size_t j){return pi[i]>pi[j];});
  if (rank.size()>3) {
    Rng rng(seed);
    rank[2]=rank[2+rng.below(uint32_t(rank.size()-2))];
    rank.resize(3);
  }
  return {rank,pi};
}

struct WCompare {std::vector<float> fixed,learn;bool usable=false;};

WCompare w_evaluate(const std::vector<Game>& worlds,const PublicPrefix& common,const WChoices& cand,
    const PublicDecision& input,int focal,const Rules& rules,const WModel& model,bool alt,WStats& stats) {
  WCompare out{std::vector<float>(cand.index.size()),std::vector<float>(cand.index.size())};
  if (worlds.size()!=search_world_count) return out;
  double hindsight=0.;
  for (const auto& world:worlds) {
    float best=0;
    for (size_t j=0;j<cand.index.size();++j) {
      const auto ev=w_leaf(world,common,input.legal[cand.index[j]],focal,rules,model,alt,stats);
      if (!ev.valid) return out;
      out.fixed[j]+=ev.fixed/search_world_count;
      out.learn[j]+=ev.learn/search_world_count;
      best=std::max(best,ev.learn);
    }
    hindsight+=best/search_world_count;
  }
  out.usable=true;
  stats.fusion_gap+=hindsight-out.learn[w_best(out.learn)];
  return out;
}

struct WSelection {size_t move;std::vector<float> target;bool trained=false;};

WSelection w_select(const Observation& view,const PublicDecision& in,const SearchHistory& history,
    const PublicPrefix& common,const Rules& rules,const WModel& m,const SlotPrior& prior,uint64_t seed,
    int arm,bool diagnostic,WStats& stats) {
  const auto p=w_forward(m,w_features(nonzero(in.board),rules.marshal_reveals_flag),in.action).pi;
  const auto cand=w_candidates(p,seed);
  const size_t bare=cand.index.front();
  WSelection out{bare,p};
  const auto tick=WTimer::now();
  const auto worlds=compatible_worlds(history,view,in,prior,rules,seed);
  stats.posterior_s+=w_seconds(tick);
  ++stats.attempts;
  const auto t=WTimer::now();
  const auto a=w_evaluate(worlds,common,cand,in,view.viewer,rules,m,false,stats);
  stats.search_s+=w_seconds(t);
  if (!a.usable) return out;
  ++stats.complete;
  const size_t learned=w_best(a.learn);
  if (diagnostic) {
    const auto d=WTimer::now();
    const auto held=compatible_worlds(history,view,in,prior,rules,mix_seed(seed,91009));
    stats.posterior_s+=w_seconds(d);
    const auto begin=WTimer::now();
    WStats shadow;
    const auto b=w_evaluate(held,common,cand,in,view.viewer,rules,m,false,shadow);
    if (b.usable) {++stats.held;stats.flips+=w_best(b.learn)!=learned;}
    const auto c=w_evaluate(worlds,common,cand,in,view.viewer,rules,m,true,shadow);
    if (c.usable) {++stats.reply_tests;stats.replies_changed+=w_best(c.learn)!=learned;}
    stats.search_s+=w_seconds(begin);
  }
  out.move=cand.index[arm==2?learned:(arm==1?w_best(a.fixed):0)];
  stats.changed+=out.move!=bare;
  stats.probe+=learned==2 && p.size()>3;
  // Full legal support survives as a small prior mixture; the rest is search-improved.
  std::vector<float> target=a.learn;
  for (auto& z:target) z*=12.f;
  w_softmax(target);
  for (auto& z:out.target) z*=.1f;
  for (size_t j=0;j<target.size();++j) out.target[cand.index[j]]+=.9f*target[j];
  out.trained=true;
  return out;
}
