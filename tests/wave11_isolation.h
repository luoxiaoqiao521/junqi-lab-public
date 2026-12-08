void w_compare_swaps(const State& a,const State& b,int swap,const Rules& rules,const WModel& model,const SlotPrior& prior) {
  WTable x(a),y(b);
  const int focal=a.to_move;
  const bool private_root=swap==focal;
  for (int i=0;i<(private_root?6:4);++i) {
    std::vector<Move> legal;legal_moves(x.game.state,legal);
    const auto it=std::find_if(legal.begin(),legal.end(),[&](Move m){
      return x.game.state.seat_at[m.to]<0 && is_legal(y.game.state,m);
    });
    expect_value(it!=legal.end(),"missing matched prefix");
    x.advance(*it,rules);y.advance(*it,rules);
  }
  const auto v=observe(x.game.state,kNone),u=observe(y.game.state,kNone);
  expect_value(same_observation(v,u) && w_proxy(v,x.shared,rules,model)==w_proxy(u,y.shared,rules,model),
               "public partner prediction changed under dark substitution");
  const int actor=x.game.state.to_move;
  auto eval=[&](WTable& table) {
    const auto input=table.game.input(rules,actor);
    WStats stats;
    return w_select(observe(table.game.state,actor),input,table.seats[actor],table.shared,rules,model,prior,
                    543211,2,true,stats);
  };
  const auto p=eval(x),q=eval(y);
  expect_value(p.target==q.target && p.move==q.move && p.trained==q.trained,"pilot search isolation failure");
}

void w_isolation(const Rules& rules,const char* file,const char* prior_file) {
  const auto model=w_load(file);
  const auto prior=site_prior(prior_file);
  Rng rng(110601);
  for (int n=0;n<16;++n) {
    int8_t layout[kSeats][kPiecesPerSeat]{};
    for (auto& row:layout) generate_layout(row,rng);
    State initial;
    const int focal=n%4;
    init_state(initial,layout,focal,rules);
    for (int seat:{focal^1,focal^2,focal}) {
      auto& row=layout[seat];bool changed=false;
      for (int i=0;i<kPiecesPerSeat && !changed;++i) for (int j=i+1;j<kPiecesPerSeat && !changed;++j) {
        if (row[i]<Platoon || row[j]<Platoon || row[i]==row[j]) continue;
        std::swap(row[i],row[j]);
        if (valid_layout(row)) {
          State other;init_state(other,layout,focal,rules);
          w_compare_swaps(initial,other,seat,rules,model,prior);changed=true;
        }
        std::swap(row[i],row[j]);
      }
      expect_value(changed,"no hidden substitution");
    }
  }
  std::cout<<"{\"enemy\":16,\"partner\":16,\"own_private_public_proxy\":16}\n";
}
