#pragma once
#include "../sim/public_policy_value_input.h"
#include "single_rules_cases.h"
#include <chrono>
#include <numeric>
#include <utility>

namespace jq {

inline size_t pv_index(const PublicDecision& input, Move move) {
  const auto i=std::find(input.legal.begin(),input.legal.end(),move);
  expect_value(i!=input.legal.end(),"missing legal fixture action");
  return static_cast<size_t>(i-input.legal.begin());
}

inline Move pv_fixed_reply(const Observation& view, const std::vector<Move>& legal, bool retaliate) {
  if (retaliate) for (const auto move : legal)
    if (view.rank_at(move.to)==Flag) return move;
  for (const auto move : legal) if (view.seat_at(move.to)<0) return move;
  return legal.front();
}

inline float pv_fixture_return(State state, const Rules& rules, Move choice, bool retaliate,
                               Outcome outcome, unsigned* plies) {
  const int learner=state.to_move;
  expect_value(is_legal(state,choice),"illegal probe or alternative");
  const auto first=step(state,choice,rules);
  expect_value(first.outcome==outcome,"fixture collision did not match its public outcome");
  int decisions=1;
  while (state.result==Result::Ongoing && decisions<=rules.no_progress_limit+2) {
    const auto next=seat_decision(state);
    const auto reply=pv_fixed_reply(next.observation,next.actions,retaliate);
    expect_value(is_legal(state,reply),"fixed public reply is illegal");
    step(state,reply,rules);
    ++decisions;
  }
  *plies+=static_cast<unsigned>(decisions);
  const auto score=team_score(state.result,learner);
  expect_value(score.has_value(),"unsettled tactical fixture");
  return static_cast<float>(*score);
}

inline std::vector<PublicExample> pv_tactical_cases(const Rules& rules) {
  unsigned plies=0;
  std::vector<PublicExample> examples;
  for (bool sacrifice : {true,false}) {
    auto state=single_case_state();
    state.no_progress=rules.no_progress_limit-(sacrifice ? 2 : 1);
    state.flag_revealed[0]=true;
    place_single_case_piece(state,1,22,Platoon);
    place_single_case_piece(state,2,0,Engineer);
    place_single_case_piece(state,26,21,sacrifice ? Bomb : Engineer);
    if (!sacrifice) place_single_case_piece(state,27,23,Engineer);
    const Move quiet{22,17}, probe{22,static_cast<uint8_t>(sacrifice ? 21 : 23)};
    const auto outcome=sacrifice ? Outcome::BothRemoved : Outcome::AttackerWins;
    for (bool retaliate : {true,false}) {
      const auto a=pv_fixture_return(state,rules,probe,retaliate,outcome,&plies);
      const auto b=pv_fixture_return(state,rules,quiet,retaliate,Outcome::Move,&plies);
      expect_value(a==(sacrifice ? 1.f : retaliate ? 0.f : .5f),"wrong probe team return");
      expect_value(b==(sacrifice && retaliate ? 0.f : .5f),"wrong quiet team return");
      if (retaliate) {
        auto input=encode_public_decision(observe(state,0),{},rules.ccw);
        const auto preferred=pv_index(input,a>b ? probe : quiet);
        examples.push_back({std::move(input),preferred,a,true});
      }
      std::cout << "PV tactical sacrifice=" << sacrifice << " retaliate=" << retaliate
                << " probe=" << a << " quiet=" << b << '\n';
    }
  }
  std::cout << "PASS public reply counterexamples branches=8 plies=" << plies << '\n';
  return examples;
}

inline void pv_collision_evidence(const Rules& rules) {
  auto state=single_case_state();
  state.ply=state.no_progress=0;
  place_single_case_piece(state,1,22,Engineer);
  place_single_case_piece(state,2,0,Platoon);
  place_single_case_piece(state,26,23,Division);
  const auto before=observe(state,0);
  PublicPrefix prefix(before);
  const Move attack{22,23};
  expect_value(is_legal(state,attack),"public collision fixture action illegal");
  const auto event=step(state,attack,rules);
  const auto after=observe(state,0);
  prefix.advance(before,after,attack,event.outcome,event.skipped_mask,event.eliminated_mask,rules);
  const auto input=encode_public_decision(after,prefix.history(),rules.ccw);
  const auto node=23*pv_node_width;
  expect_value(event.outcome==Outcome::DefenderWins && input.board[node+4]==1.f &&
               input.board[node+19]==1.f && input.board[node+20+Bomb]==1.f &&
               input.board[node+20+Engineer]==1.f && input.board[node+20+Division]==0.f &&
               input.legal.empty() && predict_public(PublicModel{},input).policy.empty(),
               "public collision evidence, exclusion or non-actor mask failed");
}

inline void pv_retirement_cases(const Rules& rules, const PublicModel& model) {
  for (bool partner : {false,true}) {
    auto state=single_case_state();
    state.no_progress=0;
    state.out[2]=state.out[3]=false;
    place_single_case_piece(state,1,partner ? 23 : 22,Platoon);
    place_single_case_piece(state,26,partner ? 30 : 23,Engineer);
    place_single_case_piece(state,50,86,Flag);
    place_single_case_piece(state,51,21,partner ? Bomb : Engineer);
    place_single_case_piece(state,75,116,Flag);
    place_single_case_piece(state,76,90,Engineer);
    const int viewer=partner ? 2 : 0, retired=partner ? 0 : 1;
    // The acting last mover locks itself in HQ, or the actor clears an enemy's last mover.
    const auto action=partner ? Move{23,28} : Move{22,23};
    const auto before=encode_public_decision(observe(state,viewer),{},rules.ccw);
    expect_value(is_legal(state,action),"retirement fixture action illegal");
    const auto event=step(state,action,rules);
    expect_value(event.eliminated_mask==(1u<<retired) && state.result==Result::Ongoing &&
                 state.to_move==(partner ? 1 : 2),"actual seat order after retirement");
    const auto after=encode_public_decision(observe(state,viewer),{},rules.ccw);
    const int active=kNodes*pv_node_width+relative_seat(retired,viewer);
    expect_value(before.board[active]==1.f && after.board[active]==0.f,"stale retirement input");
    unsigned calls=0;
    predict_public(model,encode_public_decision(observe(state,state.to_move),{},rules.ccw),&calls);
    expect_value(calls==1,"post-retirement decision was not encoded");
  }
}

inline void pv_hidden_worlds(const PublicModel& model, const Rules& rules) {
  Rng rng(2119);
  int8_t layouts[kSeats][kPiecesPerSeat];
  for (auto& layout : layouts) generate_layout(layout,rng);
  State a,b;
  init_state(a,layouts,0,rules);
  const auto left=std::find(std::begin(layouts[3]),std::end(layouts[3]),Battalion);
  const auto right=std::find(std::begin(layouts[3]),std::end(layouts[3]),Regiment);
  std::iter_swap(left,right);
  init_state(b,layouts,0,rules);
  expect_value(state_hash(a)!=state_hash(b),"hidden truth was not perturbed");
  PublicPrefix first(observe(a,0)), second(observe(b,0));
  for (int i=0; i<8; ++i) {
    const auto next=seat_decision(a);
    const auto move=std::find_if(next.actions.begin(),next.actions.end(),[&](Move m) {
      return next.observation.seat_at(m.to)<0;
    });
    expect_value(move!=next.actions.end() && is_legal(b,*move),"no common quiet history");
    const auto before_a=observe(a,0), before_b=observe(b,0);
    const auto ea=step(a,*move,rules), eb=step(b,*move,rules);
    first.advance(before_a,observe(a,0),*move,ea.outcome,ea.skipped_mask,ea.eliminated_mask,rules);
    second.advance(before_b,observe(b,0),*move,eb.outcome,eb.skipped_mask,eb.eliminated_mask,rules);
  }
  const auto x=encode_public_decision(observe(a,0),first.history(),rules.ccw);
  const auto y=encode_public_decision(observe(b,0),second.history(),rules.ccw);
  expect_value(!x.legal.empty() && x.board==y.board && x.legal==y.legal && x.action==y.action,
               "hidden truth changed public model inputs");
  const auto px=predict_public(model,x), py=predict_public(model,y);
  expect_value(px.policy==py.policy && px.value==py.value,"hidden truth changed scores");
  const auto unknown=encode_public_decision(observe(a,0),{},rules.ccw);
  expect_value(x.board!=unknown.board && x.legal==unknown.legal,"unknown prefix evidence not marked");
}

inline PublicExample pv_expression_case(int left, int right, bool heldout) {
  auto state=single_case_state();
  state.ply=14;
  place_single_case_piece(state,1,22,Platoon);
  place_single_case_piece(state,26,23,Engineer);
  for (int i=0; i<3; ++i) {
    place_single_case_piece(state,27+i,40+5*left+i,Platoon);
    place_single_case_piece(state,30+i,70+5*right+i,Engineer);
  }
  if (heldout) place_single_case_piece(state,33,111,Engineer);
  PublicExample row{encode_public_decision(observe(state,0),{},true)};
  row.preferred=pv_index(row.input,left!=right ? Move{22,23} : Move{22,18});
  row.team_return=float(left!=right);
  row.settled=true;
  return row;
}

inline void pv_interaction_contract(const std::array<PublicExample,4>& rows) {
  for (size_t i=0; i<rows[0].input.board.size(); ++i)
    expect_value(rows[0].input.board[i]+rows[3].input.board[i] ==
                 rows[1].input.board[i]+rows[2].input.board[i],"linear contrast is not additive");
  for (const auto& row : rows)
    expect_value(row.input.legal==rows[0].input.legal && row.input.action==rows[0].input.action,
                 "linear contrast changed the candidate set or action features");
}

struct PVLinear {
  // Bilinear in the raw board and action, with neither hidden layer.
  std::vector<float> weights=std::vector<float>(pv_width*pv_action_width);
  std::array<float,pv_action_width> bias{};
  std::array<float,pv_width> value_weights{};
  float value_bias=0.f;
  std::vector<float> predict(const PublicDecision& input) const {
    auto context=bias;
    for (int i=0; i<pv_width; ++i) if (input.board[i])
      for (int j=1; j<pv_action_width; ++j)
        context[j]+=weights[i*pv_action_width+j]*input.board[i];
    return public_distribution(input,context);
  }
  float value(const PublicDecision& input) const {
    float logit=value_bias;
    for (int i=0; i<pv_width; ++i) if (input.board[i]) logit+=value_weights[i]*input.board[i];
    return 1.f/(1.f+std::exp(-logit));
  }
  void update(const PublicExample& row, float rate) {
    if (!row.settled) return;
    const auto error=public_policy_error(row,predict(row.input));
    const float v=value(row.input), value_error=(v-row.team_return)*v*(1.f-v);
    value_bias-=rate*value_error;
    for (int j=1; j<pv_action_width; ++j) bias[j]-=rate*error[j];
    for (int i=0; i<pv_width; ++i) if (row.input.board[i]) {
      value_weights[i]-=rate*value_error*row.input.board[i];
      for (int j=1; j<pv_action_width; ++j)
        weights[i*pv_action_width+j]-=rate*error[j]*row.input.board[i];
    }
  }
};

inline void pv_check_bad_models(const std::filesystem::path& path, uint64_t rule_hash) {
  const auto original=read_text(path.string());
  const std::array<std::pair<size_t,std::string>,4> edits{{
    {0,"X"}, {8,"X"}, {28,"X"}, {36,std::string("\0\0\xc0\x7f",4)}
  }};
  auto bad=path;
  bad += ".bad";
  for (const auto& edit : edits) {
    auto damaged=original;
    damaged.replace(edit.first,edit.second.size(),edit.second);
    std::ofstream out(bad,std::ios::binary);
    out.write(damaged.data(),static_cast<std::streamsize>(damaged.size()));
    out.close();
    bool rejected=false;
    try { load_public_model(bad,rule_hash); } catch (const std::runtime_error&) { rejected=true; }
    expect_value(rejected,"corrupt public model accepted");
  }
  std::filesystem::remove(bad);
}

inline void pv_write_delayed_overflow_model(std::filesystem::path path, uint64_t rule_hash) {
  PublicModel extreme;
  const float largest=std::numeric_limits<float>::max();
  // Any moved bit activates two shared units. Their finite weights overflow one policy coefficient.
  for (int node=0; node<kNodes; ++node) extreme.weights[pv_w1+node*pv_node_width+17]=100.f;
  extreme.weights[pv_w2]=100.f;
  extreme.weights[pv_w2+pv_first]=100.f;
  extreme.weights[pv_policy+pv_hidden]=largest;
  extreme.weights[pv_policy+pv_hidden+1]=largest;
  path += ".overflow";
  save_public_model(path,extreme,rule_hash);
}

inline void pv_evaluate(const PublicModel& model, const PublicModel& loaded, const PVLinear& linear) {
  const std::array<PublicExample,4> heldout{pv_expression_case(0,0,true),pv_expression_case(0,1,true),
                                           pv_expression_case(1,0,true),pv_expression_case(1,1,true)};
  pv_interaction_contract(heldout);
  int nonlinear_hits=0, linear_hits=0;
  double squared_error=0, linear_squared_error=0;
  for (size_t index=0; index<heldout.size(); ++index) {
    const auto& row=heldout[index];
    const auto other=pv_index(row.input,row.team_return==1.f ? Move{22,18} : Move{22,23});
    unsigned calls=0;
    const auto pred=predict_public(loaded,row.input,&calls);
    const auto before=predict_public(model,row.input);
    const auto baseline=linear.predict(row.input);
    expect_value(calls==1 && pred.policy==before.policy && pred.value==before.value &&
                 pred.probability(row.input,Move{128,128})==0.f &&
                 std::abs(std::accumulate(pred.policy.begin(),pred.policy.end(),0.f)-1.f)<1e-6f,
                 "reload, one encoding or policy mask failed");
    nonlinear_hits+=pred.policy[row.preferred]>pred.policy[other];
    linear_hits+=baseline[row.preferred]>baseline[other];
    squared_error+=std::pow(pred.value-row.team_return,2);
    linear_squared_error+=std::pow(linear.value(row.input)-row.team_return,2);
    std::cout << "PV expression " << index/2 << index%2 << " p=" << pred.policy[row.preferred]
              << " vs=" << pred.policy[other] << " v=" << pred.value
              << " linear_p=" << baseline[row.preferred] << " vs=" << baseline[other] << '\n';
  }
  expect_value(nonlinear_hits==4 && linear_hits<4,"held-out nonlinear interaction not established");
  std::cout << "PASS expression heldout_rank=" << nonlinear_hits << "/4 linear_rank=" << linear_hits
            << "/4 value_rmse=" << std::sqrt(squared_error/4)
            << " linear_value_rmse=" << std::sqrt(linear_squared_error/4) << '\n';
}

inline PublicExample pv_cutoff(Rules rules) {
  auto state=single_case_state();
  state.no_progress=0;
  rules.truncation_cap=state.ply+1;
  place_single_case_piece(state,1,22,Platoon);
  place_single_case_piece(state,26,30,Engineer);
  PublicExample row{encode_public_decision(observe(state,0),{},rules.ccw)};
  const Move quiet{22,17};
  row.preferred=pv_index(row.input,quiet);
  step(state,quiet,rules);
  const auto score=team_score(state.result,0);
  expect_value(state.result==Result::Truncated && !score,"expected an actual masked truncation");
  row.settled=score.has_value();
  return row;
}

inline void pv_clock_cases(const Rules& rules,std::filesystem::path path) {
  auto state=single_case_state();
  place_single_case_piece(state,1,22,Platoon);
  place_single_case_piece(state,26,30,Engineer);
  auto early=observe(state,0),late=early;
  early.quiet_clock=0;
  late.quiet_clock=std::max(1,rules.no_progress_limit-1);
  const auto old=encode_public_decision(late,{},rules.ccw);
  const auto initial=encode_public_decision(early,{},rules.ccw,PublicEncoding::QuietClock);
  const auto near=encode_public_decision(late,{},rules.ccw,PublicEncoding::QuietClock);
  expect_value(initial.legal==near.legal && initial.action==near.action &&
               initial.board[pv_clock_feature]==0.f && near.board[pv_clock_feature]>0.f,
               "public clock did not distinguish same-position roots");
  PublicModel model;
  model.encoding=PublicEncoding::QuietClock;
  model.weights[pv_w1+pv_clock_feature]=1.f;
  model.weights[pv_w2]=1.f;
  model.weights[pv_value]=1.f;
  path += ".clock";
  save_public_model(path,model,rules_hash(rules));
  const auto loaded=load_public_model(path,rules_hash(rules));
  expect_value(loaded.encoding==model.encoding && loaded.weights==model.weights &&
               predict_public(loaded,initial).value<predict_public(loaded,near).value,
               "versioned public clock did not survive reload");
  bool rejected=false;
  try { predict_public(loaded,old); }
  catch (const std::invalid_argument&) { rejected=true; }
  expect_value(rejected,"clock model accepted an old input encoding");
  std::cout<<"PASS public clock model encoding=JQPV0002 same legal moves different counter\n";
}

inline void pv_action_interaction_cases(const Rules& rules,std::filesystem::path path) {
  auto state=single_case_state();
  place_single_case_piece(state,1,20,Platoon);
  place_single_case_piece(state,2,24,Marshal);
  const auto view=observe(state,0);
  const auto input=encode_public_decision(view,{},rules.ccw,PublicEncoding::ActionInteraction);
  const auto prior=encode_public_decision(view,{},rules.ccw,PublicEncoding::QuietClock);
  expect_value(input.board==prior.board && input.legal==prior.legal,"policy-only control changed input or legal list");
  PublicModel model(PublicEncoding::ActionInteraction);
  const auto shape=public_head_shape(model.encoding);
  const auto a=pv_index(input,{20,21}),b=pv_index(input,{20,23});
  const auto c=pv_index(input,{24,21}),d=pv_index(input,{24,23});
  const auto mid=pv_index(input,{20,22});
  for (int i=0; i<pv_action_width; ++i)
    expect_value(std::abs(prior.action[a][i]-prior.action[b][i]-prior.action[c][i]+prior.action[d][i])<1e-6f,
                 "legacy rectangle is no longer additive");
  model.weights[shape.bias+pv_rank_lateral]=8.f;
  const auto swap=predict_public(model,input);
  expect_value(swap.policy[a]>swap.policy[b] && swap.policy[d]>swap.policy[c],"opposite orders are not expressible");
  model.weights[shape.bias+pv_rank_lateral]=0.f;
  model.weights[shape.bias+pv_central_target]=4.f;
  const auto center=predict_public(model,input);
  expect_value(center.policy[mid]>center.policy[a] && center.policy[mid]>center.policy[b],"central square lost to endpoints");
  const auto w0=model.weights[shape.bias+pv_source_rank+Marshal];
  expect_value(update_public_model(model,{input,d,1.f,true},.02f) &&
               model.weights[shape.bias+pv_source_rank+Marshal]>w0,"training ignored the mover rank feature");
  path += ".interaction";
  save_public_model(path,model,rules_hash(rules));
  const auto loaded=load_public_model(path,rules_hash(rules));
  expect_value(loaded.weights==model.weights && loaded.encoding==model.encoding &&
               predict_public(loaded,input).policy==predict_public(model,input).policy,
               "interactions changed after reload");
  bool rejected=false;
  try { predict_public(loaded,prior); }
  catch (const std::invalid_argument&) { rejected=true; }
  expect_value(rejected,"same-board old action encoding was accepted");
  std::cout<<"PASS JQPV0003 action interaction reversed preferences, central square, rank update and reload\n";
}

inline void pv_target_context_cases(const Rules& rules,std::filesystem::path path) {
  auto state=single_case_state();
  place_single_case_piece(state,1,51,Engineer);
  place_single_case_piece(state,26,52,Corps);
  const Move capture_flag{51,56},contact{51,52};
  expect_value(is_legal(state,capture_flag) && is_legal(state,contact),"target context needs legal rival contacts");
  const auto dark=observe(state,0);
  state.flag_revealed[1]=true;
  const auto light=observe(state,0);
  expect_value(dark.rank_at(56)==Unknown && light.rank_at(56)==Flag,"wrong fixture reveal");
  PublicHistory history;
  history.complete=true;
  history.moved[52]=true;
  history.collision[52]=1;
  history.excluded[52]=(1u<<Flag)|(1u<<Mine);
  const auto prior=encode_public_decision(light,history,rules.ccw,PublicEncoding::ActionInteraction);
  const auto before=encode_public_decision(dark,history,rules.ccw,PublicEncoding::TargetContext);
  const auto after=encode_public_decision(light,history,rules.ccw,PublicEncoding::TargetContext);
  expect_value(prior.board==after.board && prior.legal==after.legal && before.legal==after.legal,
               "target context changed the legal table or common board");
  for (size_t i=0;i<prior.action.size();++i)
    expect_value(std::equal(prior.action[i].begin(),prior.action[i].begin()+pv_interaction_width,
                            after.action[i].begin()),"old per-action channels changed");
  const auto flag=pv_index(after,capture_flag),unknown=pv_index(after,contact);
  expect_value(before.action[flag][pv_target_flag]==0.f && after.action[flag][pv_target_flag]==1.f &&
               after.action[flag][pv_target_hq]==1.f && before.action[flag][pv_target_flag_possible]==1.f &&
               after.action[unknown][pv_target_moved]==1.f && after.action[unknown][pv_target_attacker_survived]==1.f &&
               after.action[unknown][pv_target_mine_possible]==0.f && after.action[unknown][pv_target_bomb_possible]==1.f,
               "target context lost visible flag, movement or exclusions");
  state.rank_at[52]=state.rank_of[26]=Bomb;
  const auto hidden=encode_public_decision(observe(state,0),history,rules.ccw,PublicEncoding::TargetContext);
  expect_value(after.board==hidden.board && after.legal==hidden.legal && after.action==hidden.action,
               "target context consumed opponent truth");
  PublicModel model(PublicEncoding::TargetContext);
  const auto shape=public_head_shape(model.encoding);
  model.weights[shape.bias+pv_target_flag]=4.f;
  model.weights[shape.bias+pv_target_moved]=1.f;
  expect_value(predict_public(model,after).policy[flag]>predict_public(model,after).policy[unknown] &&
               predict_public(model,before).policy[flag]<predict_public(model,before).policy[unknown],
               "visible flag role did not change the action order");
  const auto coefficient=model.weights[shape.bias+pv_target_flag];
  expect_value(update_public_model(model,{after,flag,0.f,true,true},.01f,PublicFit::PolicyOnly) &&
               model.weights[shape.bias+pv_target_flag]>coefficient,"target role has no policy gradient");
  path += ".target";
  save_public_model(path,model,rules_hash(rules));
  const auto loaded=load_public_model(path,rules_hash(rules));
  expect_value(loaded.encoding==model.encoding && loaded.weights==model.weights &&
               predict_public(loaded,after).policy==predict_public(model,after).policy &&
               predict_public(loaded,after).policy==predict_public(loaded,hidden).policy,"target role reload or isolation failed");
  bool rejected=false;
  try { predict_public(loaded,prior); }
  catch (const std::invalid_argument&) { rejected=true; }
  expect_value(rejected,"target-context model accepted old action features");
  std::cout<<"PASS public target context encoding=JQPV0004 channels="<<shape.actions<<" prior legal retained\n";
}

inline void public_policy_value_cases(const Rules& rules, const std::filesystem::path& path) {
  const auto started=std::chrono::steady_clock::now();
  const auto tactical=pv_tactical_cases(rules);
  pv_collision_evidence(rules);
  constexpr uint64_t seed=41019;
  constexpr int epochs=4000;
  constexpr float rate=.01f;
  const std::array<PublicExample,4> train{pv_expression_case(0,0,false),pv_expression_case(0,1,false),
                                         pv_expression_case(1,0,false),pv_expression_case(1,1,false)};
  auto model=initialize_public_model(seed);
  const auto initial=model.weights;
  expect_value(!update_public_model(model,pv_cutoff(rules),rate) && initial==model.weights,
               "truncation updated weights");
  PVLinear linear;
  unsigned updates=0, terminal_updates=0;
  Rng order(seed);
  std::array<unsigned,4> indices{0,1,2,3};
  for (int epoch=0; epoch<epochs; ++epoch) {
    for (unsigned i=4; i>1; --i) std::swap(indices[i-1],indices[order.below(i)]);
    for (const auto index : indices) {
      updates+=update_public_model(model,train[index],rate);
      linear.update(train[index],rate);
    }
    if (epoch%16==0) for (const auto& row : tactical) {
      terminal_updates+=update_public_model(model,row,rate);
      linear.update(row,rate);
    }
  }
  for (const auto span : {std::make_pair(pv_w1,pv_w2),std::make_pair(pv_w2,pv_policy),
                          std::make_pair(pv_policy,pv_value),std::make_pair(pv_value,pv_parameters)})
    expect_value(!std::equal(initial.begin()+span.first,initial.begin()+span.second,
                 model.weights.begin()+span.first),"one parameter group did not update");
  const uint64_t rule_hash=rules_hash(rules);
  save_public_model(path,model,rule_hash);
  const auto loaded=load_public_model(path,rule_hash);
  expect_value(model.weights==loaded.weights,"float32 round-trip changed parameters");
  pv_check_bad_models(path,rule_hash);
  pv_write_delayed_overflow_model(path,rule_hash);
  pv_retirement_cases(rules,loaded);
  pv_hidden_worlds(loaded,rules);
  pv_evaluate(model,loaded,linear);
  pv_clock_cases(rules,path);
  pv_action_interaction_cases(rules,path);
  pv_target_context_cases(rules,path);
  const auto seconds=std::chrono::duration<double>(std::chrono::steady_clock::now()-started).count();
  std::cout << "PASS public policy/value encoding=JQPV0001 seed=" << seed << " rate=" << rate
            << " params=" << pv_parameters << " bytes=" << std::filesystem::file_size(path)
            << " rules=" << rule_hash << " training_roots=6 heldout_roots=4 epochs=" << epochs
            << " updates=" << updates+terminal_updates << " terminal_updates=" << terminal_updates
            << " cutoff_updates=0 seconds=" << seconds << '\n';
}

}  // namespace jq
