// Trusted table integration for the three-arm leaf search experiment.
void audit_search(const Rules& rules,const Tower& policy,const SlotPrior& prior,const m2::Compact& value) {
  Rng rng(912601);
  int nonvacuous=0;
  for (int focal=0;focal<kSeats;++focal) {
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    for (auto& layout:layouts) generate_layout(layout,rng);
    State start;
    init_state(start,layouts,focal,rules);
    for (int seat:{focal^1,focal^2}) {
      auto& layout=layouts[seat];
      bool changed=false;
      for (int i=0;i<kPiecesPerSeat && !changed;++i) for (int j=i+1;j<kPiecesPerSeat && !changed;++j) {
        if (layout[i]==layout[j] || layout[i]==Flag || layout[j]==Flag) continue;
        std::swap(layout[i],layout[j]);
        changed=valid_layout(layout);
        if (!changed) std::swap(layout[i],layout[j]);
      }
      expect_value(changed,"vacuous search fixture");
      State other;
      init_state(other,layouts,focal,rules);
      Game a(start),b(other);
      SearchHistory x(observe(start,focal)),y(observe(other,focal));
      for (int phase=0;phase<2;++phase) {
        const auto p=choose_search(seat_decision(a.state),a.input(rules,focal),
                                   x,rules,policy,prior,value,true,912601);
        const auto q=choose_search(seat_decision(b.state),b.input(rules,focal),
                                   y,rules,policy,prior,value,true,912601);
        expect_value(p.move==q.move && p.worlds==q.worlds && p.shield==q.shield && p.searched==q.searched && p.signature==q.signature,
                     "strict search changed under hidden-world substitution");
        nonvacuous+=p.worlds==4;
        if (phase!=0) continue;
        for (int step=0;step<kSeats;++step) {
          std::vector<Move> moves;
          legal_moves(a.state,moves);
          const auto move=std::find_if(moves.begin(),moves.end(),[&](Move m) {
            return a.state.seat_at[m.to]==kNone && is_legal(b.state,m);
          });
          expect_value(move!=moves.end(),"search fixture has no shared prefix action");
          StepInfo event_a{},event_b{};
          a.apply(*move,rules,&event_a);
          b.apply(*move,rules,&event_b);
          x.record(observe(a.state,focal),arena_public_event(a.state.ply,event_a),rules);
          y.record(observe(b.state,focal),arena_public_event(b.state.ply,event_b),rules);
        }
      }
      for (int i=0;i<kPiecesPerSeat;++i) layout[i]=start.rank_at[layout_slot_node(seat,i)];
    }
  }
  expect_value(nonvacuous>0,"search isolation fixture found no complete compatible world set");
  std::cout<<"{\"bitwise_isolation_cases\":16,\"complete_world_set_cases\":"<<nonvacuous<<"}\n";
}

void audit_search_models(const Rules& rules,const std::string& policy_path,
                         const std::string& prior_path,const std::string& value_path) {
  const auto hash=rules_hash(rules);
  Model policy;
  model_io(policy,policy_path,hash,false);
  const auto prior=site_prior(prior_path);
  const auto value=m2::load_compact(value_path,hash);
  audit_search(rules,policy.policy,prior,value);
}

struct SearchTelemetry {
  int decisions=0, attempted=0, available=0, changed=0, shielded=0;
};

Move search_turn(Table& table,const SearchHistory& history,const Rules& rules,const Tower& policy,
                 const SlotPrior& prior,const m2::Compact& value,bool use_value,
                 uint64_t seed,SearchTelemetry& telemetry) {
  const auto input=table.game.input(rules,table.focal);
  const auto p=policy_prediction(policy,input);
  const auto fallback=input.legal[std::max_element(p.begin(),p.end())-p.begin()];
  const auto choice=choose_search(seat_decision(table.game.state),input,
                                  history,rules,policy,prior,value,use_value,seed);
  telemetry.attempted+=choice.searched;
  telemetry.available+=choice.worlds==4;
  telemetry.shielded+=choice.shield;
  telemetry.changed+=!(choice.move==fallback);
  if (!table.focal_moved) table.first_focal=choice.move;
  table.focal_moved=true;
  return choice.move;
}

void search_game(char** args,const Rules& rules,const std::string& rule_text) {
  const int episode=std::stoi(args[4]),first_actor=std::stoi(args[5]),focal=std::stoi(args[6]);
  const auto seed=std::stoull(args[7]),hash=rules_hash(rules);
  const std::string arm=args[11];
  expect_value(arm=="bare" || arm=="prior" || arm=="value","unknown leaf search arm");
  Table table(state_from(args[3],first_actor,rules),episode,focal,false,seed,false);
  std::optional<SearchHistory> history;
  if (arm!="bare") history.emplace(observe(table.game.state,focal));
  Model model;
  model_io(model,args[8],hash,false);
  const auto prior=site_prior(args[9]);
  const auto value=m2::load_compact(args[10],hash);
  SearchTelemetry stats;
  std::cout<<"{\"type\":\"continuation_start\",\"episode\":"<<episode<<",\"focal\":"<<focal
           <<",\"recipients\":"<<table.recipients<<",\"root_ply\":0,\"forced_first\":0}"<<std::endl;
  arena_referee_init(table.game.state,rules,episode,rule_text,"1111");
  while (table.game.state.result==Result::Ongoing && table.game.state.ply<cap) {
    const int actor=table.game.state.to_move;
    stats.decisions+=actor==focal;
    Move move{};
    if (table.recipients&(1u<<actor)) move=table.external(actor);
    else if (actor==focal && history) move=search_turn(table,*history,rules,model.policy,prior,value,arm=="value",
                                                       mix_seed(seed,uint64_t(table.game.state.ply)),stats);
    else move=table.native(rules,actor,nullptr,model.policy);
    StepInfo detail{};
    table.events.push_back(table.game.apply(move,rules,&detail));
    if (history && unsigned(table.game.state.ply)<=search_limit_ply) history->record(observe(table.game.state,focal),table.events.back(),rules);
  }
  std::cout<<"{\"type\":\"continuation_end\",\"episode\":"<<episode<<",\"score\":"
           <<points(table.game.state.result,focal)<<",\"result\":"<<int(table.game.state.result)
           <<",\"baseline\":-1,\"plies\":"<<table.game.state.ply<<",\"external_turns\":"<<table.external_turns
           <<",\"focal_teacher_turns\":0,\"focal_teacher_agreement\":0,\"searched\":"<<stats.attempted
           <<",\"proved_worlds\":"<<stats.available<<",\"shielded\":"<<stats.shielded
           <<",\"changed\":"<<stats.changed<<",\"decisions\":"<<stats.decisions
           <<",\"first_focal\":"<<(table.focal_moved?int(table.first_focal.from)*kNodes+table.first_focal.to:-1)
           <<'}'<<std::endl;
}
