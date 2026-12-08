// Referee and hidden-world fixtures for single-seat v3 residual comparisons.
void residual_table(char** args,const Rules& rules,const std::string& rule_text) {
  const int episode=std::stoi(args[4]), first_actor=std::stoi(args[5]), focal=std::stoi(args[6]);
  const auto seed=std::stoull(args[7]);
  const std::string partner=args[8];
  expect_value(episode>0 && first_actor>=0 && first_actor<kSeats && focal>=0 && focal<kSeats &&
               (partner=="v3" || partner=="route" || partner=="terminal"),"invalid v3 residual table");
  Table table(state_from(args[3],first_actor,rules),episode,focal,true,seed,false);
  table.terminal_partner=partner=="terminal";
  if (partner!="v3") table.recipients&=~(1u<<(focal^2));
  Tower unused(actions);
  std::cout<<"{\"type\":\"continuation_start\",\"episode\":"<<episode<<",\"focal\":"<<focal
           <<",\"recipients\":"<<table.recipients<<",\"root_ply\":0,\"forced_first\":0}"<<std::endl;
  arena_referee_init(table.game.state,rules,episode,rule_text,"1111");
  while (table.game.state.result==Result::Ongoing && table.game.state.ply<cap) {
    const int actor=table.game.state.to_move;
    const auto move=(table.recipients&(1u<<actor))?table.external(actor):
      table.native(rules,actor,nullptr,unused);
    table.events.push_back(table.game.apply(move,rules));
  }
  std::cout<<"{\"type\":\"continuation_end\",\"episode\":"<<episode<<",\"score\":"
           <<points(table.game.state.result,focal)<<",\"result\":"<<int(table.game.state.result)
           <<",\"baseline\":-1,\"plies\":"<<table.game.state.ply
           <<",\"external_turns\":"<<table.external_turns
           <<",\"focal_teacher_turns\":0,\"focal_teacher_agreement\":0}"<<std::endl;
}

void residual_swap(int8_t (&layout)[kPiecesPerSeat]) {
  for (int i=0;i<kPiecesPerSeat;++i) for (int j=i+1;j<kPiecesPerSeat;++j) {
    if (layout[i]==layout[j] || layout[i]==Flag || layout[j]==Flag) continue;
    std::swap(layout[i],layout[j]);
    if (valid_layout(layout)) return;
    std::swap(layout[i],layout[j]);
  }
  throw std::runtime_error("vacuous v3 residual hidden swap");
}

void residual_fixture_packets(Game game,const Rules& rules,const std::string& rule_text,int episode,
                              const std::vector<Move>& shared) {
  arena_referee_init(game.state,rules,episode,rule_text,"1111");
  std::vector<ArenaPublicEvent> history;
  emit_turn(game.state,history,0,episode);
  for (auto move:shared) history.push_back(game.apply(move,rules));
  emit_turn(game.state,history,0,episode);
}

void residual_isolation(const Rules& rules,const std::string& rule_text) {
  Rng rng(912659);
  int episode=1;
  for (int focal=0;focal<kSeats;++focal) {
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    for (auto& layout:layouts) generate_layout(layout,rng);
    State reference;
    init_state(reference,layouts,focal,rules);
    for (int target:{focal^1,focal^2}) {
      residual_swap(layouts[target]);
      State replacement;
      init_state(replacement,layouts,focal,rules);
      Game a(reference),b(replacement);
      std::vector<Move> shared;
      for (int step=0;step<kSeats;++step) {
        std::vector<Move> legal;
        legal_moves(a.state,legal);
        const auto move=std::find_if(legal.begin(),legal.end(),[&](Move m) {
          return a.state.seat_at[m.to]==kNone && is_legal(b.state,m);
        });
        expect_value(move!=legal.end(),"v3 residual fixture has no shared quiet action");
        const auto ea=a.apply(*move,rules),eb=b.apply(*move,rules);
        expect_value(equal_event(ea,eb) && same_observation(observe(a.state,focal),observe(b.state,focal)),
                     "v3 residual isolation changed a visible event");
        shared.push_back(*move);
      }
      expect_value(a.state.to_move==focal && b.state.to_move==focal,"v3 residual fixture did not return to viewer");
      residual_fixture_packets(Game(reference),rules,rule_text,episode,shared);
      residual_fixture_packets(Game(replacement),rules,rule_text,episode,shared);
      ++episode;
      for (int i=0;i<kPiecesPerSeat;++i) layouts[target][i]=reference.rank_at[layout_slot_node(target,i)];
    }
  }
}
