struct WTable {
  Game game;
  PublicPrefix shared;
  std::array<SearchHistory,4> seats;
  explicit WTable(const State& s):game(s),shared(observe(s,kNone)),
    seats{SearchHistory(observe(s,0)),SearchHistory(observe(s,1)),SearchHistory(observe(s,2)),SearchHistory(observe(s,3))} {}
  void advance(Move move,const Rules& rules) {
    const auto before=observe(game.state,kNone);
    const auto e=game.apply(move,rules);
    shared.advance(before,observe(game.state,kNone),move,Outcome(e.collision),uint8_t(e.skipped),uint8_t(e.retired),rules);
    for (int s=0;s<4;++s) seats[s].record(observe(game.state,s),e,rules);
  }
};

void w_stats(std::ostream& out,const WStats& s) {
  out<<",\"attempts\":"<<s.attempts<<",\"complete\":"<<s.complete<<",\"overrides\":"<<s.changed
     <<",\"held\":"<<s.held<<",\"world_flips\":"<<s.flips<<",\"low_prior_winners\":"<<s.probe
     <<",\"reply_tests\":"<<s.reply_tests<<",\"reply_flips\":"<<s.replies_changed<<",\"enemy_replies\":"<<s.enemy_replies
     <<",\"ally\":"<<s.ally<<",\"ally_match\":"<<s.ally_match<<",\"ally_abstain\":"<<s.ally_illegal
     <<",\"extensions\":"<<s.quiet_extensions<<",\"terminal_leaves\":"<<s.terminal<<",\"hindsight_sum\":"<<s.fusion_gap
     <<",\"posterior_s\":"<<s.posterior_s<<",\"search_s\":"<<s.search_s;
}

void w_game(const Rules& rules,char** args) {
  const auto start=WTimer::now();
  const auto m=w_load(args[3]),opponent=w_load(args[4]);
  const auto prior=site_prior(args[5]);
  const int seed=std::stoi(args[6]),team=std::stoi(args[7]),arm=std::stoi(args[8]);
  const int collect=std::stoi(args[9]);
  Rng rng(seed);
  int8_t layout[kSeats][kPiecesPerSeat]{};
  for (auto& row:layout) generate_layout(row,rng);
  State initial;init_state(initial,layout,seed%4,rules);
  WTable table(initial);
  std::vector<std::pair<int,WRow>> samples;
  WStats stats;
  uint64_t trace=0,opening_hash=0;
  for (const auto& row:layout) for (auto rank:row) opening_hash=mix_seed(opening_hash,uint64_t(rank+1));
  double policy_s=0.;
  while (table.game.state.result==Result::Ongoing && table.game.state.ply<400) {
    const int actor=table.game.state.to_move,ply=table.game.state.ply;
    const bool focal=team_of(actor)==team;
    const auto& model=focal?m:opponent;
    const auto t=WTimer::now();
    PublicDecision in;
    const auto pred=w_prediction(table.game,model,rules,in);
    const auto view=observe(table.game.state,actor);
    size_t move=w_best(pred.pi);
    policy_s+=w_seconds(t);
    if ((collect || focal) && ply<160 && ply%48<4) {
      const auto choice=w_select(view,in,table.seats[actor],table.shared,rules,model,prior,
                mix_seed(seed,ply),arm,collect==0,stats);
      move=choice.move;
      if (collect && choice.trained) samples.push_back({actor,WRow{w_features(nonzero(in.board),
                 rules.marshal_reveals_flag),in.action,choice.target,0}});
    }
    const auto action=in.legal[move];
    trace=mix_seed(trace,unsigned(action.from)*kNodes+action.to);
    table.advance(action,rules);
  }
  const int score=points(table.game.state.result,team);
  std::ofstream data(args[10]);
  data<<std::setprecision(9);
  if (score>=0) for (auto& item:samples) {
    item.second.label=points(table.game.state.result,item.first);
    w_write_row(data,item.second);
  }
  data.close();
  expect_value(bool(data),"failed to write training rows");
  std::cout<<"{\"score\":"<<score<<",\"plies\":"<<table.game.state.ply<<",\"trace\":\""<<trace<<"\",\"opening\":\""
           <<opening_hash<<"\",\"rows\":"<<(score<0?0:samples.size())<<",\"policy_s\":"<<policy_s
           <<",\"native_s\":"<<w_seconds(start);
  w_stats(std::cout,stats);
  std::cout<<"}\n";
}

void w_probe(const Rules& rules,char** args) {
  const auto model=w_load(args[3]);
  const auto prior=site_prior(args[4]);
  const int opening_seat=std::stoi(args[6]),from=std::stoi(args[7]),to=std::stoi(args[8]);
  WTable table(state_from(args[5],opening_seat,rules));
  std::ifstream events(args[9]);int a=0,b=0;
  while (events>>a>>b) table.advance({uint8_t(a),uint8_t(b)},rules);
  expect_value(events.eof(),"incorrect archived prefix");
  PublicDecision in;
  const auto p=w_prediction(table.game,model,rules,in);
  const auto actor=table.game.state.to_move;
  const auto target=std::find(in.legal.begin(),in.legal.end(),Move{uint8_t(from),uint8_t(to)});
  expect_value(target!=in.legal.end(),"archived probe is not legal");
  const size_t index=size_t(target-in.legal.begin());
  int hits=0,draw_seed=-1;
  for (int i=0;i<256;++i) {
    const auto c=w_candidates(p.pi,i);
    if (std::find(c.index.begin(),c.index.end(),index)!=c.index.end()) {
      ++hits;if (draw_seed<0) draw_seed=i;
    }
  }
  WStats stats;
  const auto choice=w_select(observe(table.game.state,actor),in,table.seats[actor],table.shared,rules,
                             model,prior,draw_seed<0?0:draw_seed,2,true,stats);
  std::cout<<"{\"prior_rank\":"<<1+std::count_if(p.pi.begin(),p.pi.end(),[&](float v){return v>p.pi[index];})
           <<",\"legal\":"<<p.pi.size()<<",\"included_of_256\":"<<hits<<",\"chosen_on_first_inclusion\":"
           <<int(choice.move==index);
  w_stats(std::cout,stats);
  std::cout<<"}\n";
}
