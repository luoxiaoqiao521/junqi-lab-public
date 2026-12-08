// Referee fixtures. The tested player receives a filtered view and public events.
void check_prefix_case(const State& a,const State& b,const Rules& rules,const Tower& policy,
                       const SlotPrior& prior,const m2::Compact& value,bool proxy,int seed) {
  Game g(a),h(b);
  const int viewer=proxy?(a.to_move^2):a.to_move;
  SearchHistory x(observe(a,viewer)),y(observe(b,viewer));
  for (int turn=0;turn<(proxy?6:8);++turn) {
    const auto actor=g.state.to_move;
    std::vector<Move> legal;
    legal_moves(g.state,legal);
    expect_value(legal==g.input(rules,actor).legal && legal==h.input(rules,actor).legal,"legal tables disagree");
    expect_value(same_observation(shared_view(observe(g.state,viewer)),observe(g.state,kNone)),"projection differs");
    const auto it=std::find_if(legal.begin(),legal.end(),[&](Move m){
      return g.state.seat_at[m.to]<0 && is_legal(h.state,m);
    });
    expect_value(it!=legal.end(),"no common quiet prefix");
    const auto e=g.apply(*it,rules),f=h.apply(*it,rules);
    expect_value(equal_event(e,f),"different prefix events");
    x.record(observe(g.state,viewer),e,rules);
    y.record(observe(h.state,viewer),f,rules);
    expect_value(same_observation(x.frames.back().after,y.frames.back().after),"different filtered views");
    expect_value(g.state.to_move!=actor,"fixture did not advance");
  }
  if (proxy) {
    expect_value(same_observation(shared_view(x.opening),shared_view(y.opening)),"public start differs");
    for (size_t i=0;i<x.frames.size();++i)
      expect_value(same_observation(shared_view(x.frames[i].after),shared_view(y.frames[i].after)),"public history differs");
  }
  const auto p=g.input(rules,viewer),q=h.input(rules,viewer);
  expect_value(p.legal==q.legal && p.action==q.action && p.board==q.board,"unequal actor inputs");
  // Compare the actual search only on that actor's turn.
  if (g.state.to_move==viewer) {
    const auto ca=choose_search(seat_decision(g.state),p,x,rules,policy,prior,value,true,seed);
    const auto cb=choose_search(seat_decision(h.state),q,y,rules,policy,prior,value,true,seed);
    expect_value(ca.signature==cb.signature && ca.move==cb.move && ca.worlds==cb.worlds,"search leaked identity");
  } else expect_value(policy_prediction(policy,p)==policy_prediction(policy,q),"partner prediction changed");
}

void wave11_boundary(const Rules& rules,char** args) {
  auto dark=rules;
  dark.marshal_reveals_flag=false;
  Model model;
  model_io(model,args[3],rules_hash(dark),false);
  const auto value=m2::load_compact(args[5],rules_hash(dark));
  const auto prior=site_prior(args[4]);
  Rng rng(110401);
  for (int root=0;root<16;++root) {
    int8_t layout[kSeats][kPiecesPerSeat]{};
    for (auto& row:layout) generate_layout(row,rng);
    const int focal=root%4;
    State a;
    init_state(a,layout,focal,rules);
    for (int seat:{focal^1,focal^2,focal}) {
      auto& row=layout[seat];
      bool changed=false;
      int i=0,j=0;
      for (int k=0;k<kPiecesPerSeat && !changed;++k) for (int n=k+1;n<kPiecesPerSeat && !changed;++n) {
        if (row[k]==row[n] || row[k]<Platoon || row[n]<Platoon) continue;
        std::swap(row[k],row[n]);
        if (valid_layout(row)) { changed=true;i=k;j=n; } else std::swap(row[k],row[n]);
      }
      expect_value(changed,"vacuous swap");
      State b;
      init_state(b,layout,focal,rules);
      check_prefix_case(a,b,rules,model.policy,prior,value,seat==focal,110500+root);
      std::swap(row[i],row[j]);
    }
  }
  std::cout<<"{\"enemy\":16,\"partner\":16,\"own_private_public_proxy\":16,\"event_pairs\":352}\n";
}
