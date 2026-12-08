// Player-side selectors accept filtered views and wire-format events only.
struct Prefix {
  PublicPrefix policy;
  OpeningMarks guard;
  explicit Prefix(const Observation& obs):policy(obs),guard(obs,true) {}
  void advance(const Observation& a,const Observation& b,const ArenaPublicEvent& ev,const Rules& rules) {
    const Move move{uint8_t(ev.from),uint8_t(ev.to)};
    policy.advance(a,b,move,Outcome(ev.collision),uint8_t(ev.skipped),uint8_t(ev.retired),rules);
    advance_contact_ranks(guard,a,b,move,Outcome(ev.collision),rules);
  }
};

struct Counts { int decisions=0, risk=0, unresolved=0, changed=0, actual=0, clears=0, would_risk=0; };

Move select(const Tower& model,const Observation& view,const Prefix& prefix,const Rules& rules,bool guarded,Counts& n) {
  const auto input=encode_public_decision(view,prefix.policy.history(),rules.ccw,PublicEncoding::TargetContext);
  const auto ps=policy_prediction(model,input);
  std::vector<int> order(ps.size());
  std::iota(order.begin(),order.end(),0);
  std::stable_sort(order.begin(),order.end(),[&](int a,int b){return ps[a]>ps[b];});
  const auto initial=input.legal[order.front()];
  Move choice=initial;
  auto marks=prefix.guard;
  for (int s=0;s<kSeats;++s) constrain_rank_inventory(view,marks,s);
  const auto original=public_flag_reply(view,marks,initial,rules);
  n.would_risk+=original==FlagReply::Risk;
  if (guarded) {
    const FlagObjective objective(view);
    const auto enemies=occupied_enemies(view);
    auto win=std::find_if(order.begin(),order.end(),[&](int i){return public_terminal_flag(view,input.legal[i],rules,enemies);});
    if (win!=order.end()) choice=input.legal[*win];
    else if (original==FlagReply::Risk || objective.score(view,initial,rules).objective<=-380) {
      for (auto i:order) {
        const auto proposal=input.legal[i];
        if (proposal==initial || objective.score(view,proposal,rules).objective<=-380) continue;
        if (public_flag_reply(view,marks,proposal,rules)==FlagReply::Clear) { choice=proposal; break; }
      }
    }
  }
  const auto reply=choice==initial?original:public_flag_reply(view,marks,choice,rules);
  ++n.decisions;
  n.changed+=!(choice==initial);
  n.risk+=reply==FlagReply::Risk;
  n.unresolved+=reply==FlagReply::Unresolved;
  n.clears+=reply==FlagReply::Clear;
  return choice;
}

