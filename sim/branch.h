#pragma once
#include <charconv>
#include <string_view>
#include "archive_review.h"
namespace jq::branch {
inline constexpr auto usage="Usage: junqi branch --log FILE --ply N [--policy P] [--prior F] [--move FROM,TO]... [--continuations K] [--seed N] [--continue-policy NAME [--continue-seat N]]";
inline uint64_t number(std::string_view value) {
  uint64_t n=0;
  const auto parsed=std::from_chars(value.data(),value.data()+value.size(),n);
  expect_value(parsed.ec==std::errc{} && parsed.ptr==value.data()+value.size(),"invalid branch number");
  return n;
}
inline Move action(uint64_t from,uint64_t to) {
  expect_value(from<kNodes && to<kNodes,"branch move out of bounds");
  return {static_cast<uint8_t>(from),static_cast<uint8_t>(to)};
}
struct Options {
  std::string log,policy,prior,continue_policy;
  int ply=0,count=1,continue_seat=kNone;
  std::optional<uint64_t> seed;
  std::vector<Move> moves;
};
inline Options options(int argc,char** argv) {
  Options out;
  for (int i=2;i<argc;i+=2) {
    const std::string_view key=argv[i];
    expect_value(i+1<argc,usage);
    const std::string_view value=argv[i+1];
    expect_value(!value.empty(),usage);
    if (key=="--log") out.log=value;
    else if (key=="--policy") out.policy=value;
    else if (key=="--continue-policy") out.continue_policy=value;
    else if (key=="--continue-seat") {
      const auto seat=number(value);
      expect_value(seat<kSeats,"invalid continuation seat");
      out.continue_seat=static_cast<int>(seat);
    }
    else if (key=="--prior") out.prior=value;
    else if (key=="--seed") out.seed=number(value);
    else if (key=="--ply" || key=="--continuations") {
      const auto n=number(value);
      expect_value(n<=INT32_MAX,"branch count out of range");
      (key=="--ply" ? out.ply : out.count)=static_cast<int>(n);
    } else if (key=="--move") {
      const auto comma=value.find(',');
      expect_value(comma!=value.npos,"expected move as FROM,TO");
      out.moves.push_back(action(number(value.substr(0,comma)),number(value.substr(comma+1))));
    } else throw std::runtime_error(usage);
  }
  expect_value(!out.log.empty() && out.ply>0,usage);
  expect_value(out.continue_seat==kNone || !out.continue_policy.empty(),"--continue-seat requires --continue-policy");
  return out;
}
struct Continuation {
  std::string name;
  SimulationPolicy policy;
  const LoadedOpeningPrior* prior;
  int team=kNone;
};
struct Game {
  Rules rules;
  IdentityVisibility visibility{};
  State state{};
  std::optional<DecisionHistory> history,continuation_history;
  SimulationPolicy policy;
  std::string name;
  uint64_t seed=0;
  Rng rng{0};
  Move original{};
  bool settlement=false,review=false;
  std::string_view suffix;
};
inline std::string_view next_line(std::string_view& text) {
  const auto end=text.find('\n');
  expect_value(end!=text.npos,"missing branch replay frame");
  const auto line=text.substr(0,end);
  text.remove_prefix(end+1);
  return line;
}
inline StepInfo play(Game& game,Move move) {
  const auto before=game.state;
  const auto event=step(game.state,move,game.rules);
  if (game.history) game.history->advance(before,game.state,event,game.rules);
  if (game.continuation_history) game.continuation_history->advance(before,game.state,event,game.rules);
  return event;
}
inline Move choose(const Game& game,const LoadedOpeningPrior* prior,Rng& rng,std::optional<Json>* record=nullptr,
                   const Continuation* continuation=nullptr) {
  const auto view=observe(game.state,game.state.to_move,game.visibility);
  const auto mode=continuation ? continuation->policy : game.policy;
  const auto& history=continuation ? game.continuation_history : game.history;
  if (continuation) prior=continuation->prior;
  const auto judge=game_scorer(view,game.rules,mode,history ? &*history : nullptr,
                              prior ? &prior->weights : nullptr);
  Move chosen;
  expect_value(judge.choose(rng,chosen) && is_legal(game.state,chosen),"branch policy produced no legal action");
  if (record && game.policy.records_decision()) *record=decision_record(judge,chosen);
  return chosen;
}
inline StepInfo selected_move(Game& game,const LoadedOpeningPrior* prior,std::string_view* expected,
                              const Continuation* continuation=nullptr) {
  std::optional<Json> decision;
  const auto move=choose(game,prior,game.rng,expected ? &decision : nullptr,continuation);
  const auto event=play(game,move);
  if (expected) {
    const auto frame=decision ? decision_frame(game.state,event,*decision,game.visibility,game.settlement,game.review) :
                               frame_json(game.state,&event,game.visibility,game.settlement,game.review);
    expect_value(next_line(*expected)==frame,"复现失败: self-play frame differs");
  }
  return event;
}
inline Game selfplay(std::string_view text,const Json& header,const Options& opt,const LoadedOpeningPrior* prior,
                     const Continuation* continuation) {
  expect_value(!opt.seed,"self-play uses the recorded seed");
  Game game;
  game.state=replay_initial(header,game.rules,&game.visibility);
  game.name=header.object.count("policy") ? header.at("policy").str() : "random";
  game.policy=simulation_policy(game.name);
  game.seed=number(header.at("seed").str());
  game.rng=Rng(mix_seed(game.seed,1));
  game.settlement=header.object.count("settlement_detail")!=0;
  game.review=header.object.count("review_version")!=0;
  game.history=decision_history(game.state,game.policy,game.rules);
  if (continuation) game.continuation_history=decision_history(game.state,continuation->policy,game.rules);
  const auto candidate=opt.policy.empty() ? SimulationPolicy{} : simulation_policy(opt.policy);
  auto candidate_history=decision_history(game.state,candidate,game.rules);
  const auto recorded_prior=replay_opening_prior(header,prior) ? prior : nullptr;
  expect_value(next_line(text)==frame_json(game.state,nullptr,game.visibility,false,game.review),"initial frame mismatch");
  for (int i=1;i<opt.ply;++i) {
    expect_value(game.state.result==Result::Ongoing,"branch ply exceeds the source game");
    const auto before=game.state;
    const auto event=selected_move(game,recorded_prior,&text);
    if (candidate_history) candidate_history->advance(before,game.state,event,game.rules);
  }
  expect_value(game.state.result==Result::Ongoing,"branch ply exceeds the source game");
  game.suffix=text;
  auto control=game;
  game.original=selected_move(control,recorded_prior,&text).move;
  if (!opt.policy.empty()) {
    const auto view=observe(game.state,game.state.to_move,game.visibility);
    const auto judge=game_scorer(view,game.rules,candidate,candidate_history ? &*candidate_history : nullptr,
                                prior ? &prior->weights : nullptr);
    Move selected;
    auto rng=game.rng;
    expect_value(judge.choose(rng,selected) && selected==game.original,"复现失败: override chose another move");
  }
  return game;
}
inline std::string import_archive(const ArchiveRows& raw,const std::filesystem::path& root) {
  const auto rules=read_text((root/"config/ruleset-selfplay.json").string()),obs=read_text((root/"config/observation.json").string());
  std::string verified;
  for (const bool ccw:{false,true}) {
    std::string candidate;
    try { candidate=archive_review_attempt(raw,rules,obs,ccw); }
    catch (const std::runtime_error&) { continue; }
    expect_value(verified.empty(),"JGS turn direction is ambiguous");
    verified=std::move(candidate);
  }
  expect_value(!verified.empty(),"JGS archival reproduction failed");
  return verified;
}
inline Game archive_game(const std::string& body,const Json& header,const Options& opt,const std::string& policy) {
  Game game;
  game.name=policy;
  game.policy=simulation_policy(policy);
  const auto tape=header.at("source_tape").str();
  const ArchiveRows rows(decode_archive_tape(tape));
  game.state=replay_initial(header,game.rules,&game.visibility);
  expect_value(body==archive_review_attempt(rows,dump_json(header.at("rules")),dump_json(header.at("observation")),game.rules.ccw),
               "JGS archival reproduction failed");
  game.seed=opt.seed.value_or(mix_seed(fnv1a(tape.data(),tape.size()),static_cast<uint64_t>(opt.ply)));
  game.history=decision_history(game.state,game.policy,game.rules);
  ArchiveReview replay;
  replay.state=game.state;
  replay.render_frames=false;
  int i=0;
  const auto controls=[&] {
    while (i<rows.entries && rows.byte(rows.row(i))==245) {
      replay.control(rows,rows.row(i),i+1,game.rules);
      ++i;
    }
  };
  controls();
  if (game.history) game.history->after_control(replay.state);
  while (i<rows.entries && replay.state.ply<opt.ply-1) {
    const auto before=replay.state;
    replay.play(rows,rows.row(i),i+1,game.rules);
    ++i;
    controls();
    if (game.history) game.history->advance(before,replay.state,replay.last,game.rules);
  }
  expect_value(i<rows.entries && !replay.ended,"branch ply exceeds the archive game");
  game.state=replay.state;
  replay.play(rows,rows.row(i),i+1,game.rules);
  game.original=replay.last.move;
  return game;
}
inline Result continue_game(std::ostream& out,Game game,Move root,Rng rng,const LoadedOpeningPrior* prior,bool verify,
                            const Continuation* continuation=nullptr,bool trace=false) {
  std::array<int,kSeats> delta{};
  for (int seat:game.state.seat_at) if (seat>=0) --delta[seat];
  const int start=game.state.ply,team=team_of(game.state.to_move,game.state.match);
  auto expected=game.suffix;
  std::optional<StepInfo> reply;
  if (!continuation) game.continuation_history.reset();
  if (!verify) game.rng=rng;
  auto event=verify ? selected_move(game,prior,&expected) : play(game,root);
  const auto start_seed=game.rng.s;
  std::ostringstream frames;
  while (game.state.result==Result::Ongoing) {
    const int seat=game.state.to_move;
    const auto active=continuation && team_of(seat,game.state.match)==continuation->team ? continuation : nullptr;
    const auto seed=game.rng.s;
    event=selected_move(game,prior,verify ? &expected : nullptr,active);
    if (trace) {
      if (game.state.ply>start+2) frames<<',';
      const auto& name=active ? active->name : game.name;
      const auto mode=active ? active->policy : game.policy;
      frames<<'['<<game.state.ply<<','<<seat<<','<<quote_json(mode.at(seat)==DecisionKind::Random ? "random" : name)
            <<','<<quote_json(std::to_string(seed))<<','<<int(event.move.from)<<','<<int(event.move.to)<<']';
    }
    if (!reply && team_of(event.seat,game.state.match)!=team) reply=event;
  }
  expect_value(!verify || expected.empty(),"复现失败: extra self-play frames");
  for (int seat:game.state.seat_at) if (seat>=0) ++delta[seat];
  out<<"{\"result\":"<<int(game.state.result)<<",\"plies\":"<<game.state.ply-start<<",\"end_reason\":"
     <<quote_json(end_names[int(event.end_reason)])<<",\"piece_delta\":";
  array_json(out,delta.data(),kSeats);
  out<<",\"first_opponent_reply\":";
  if (reply) out<<'['<<int(reply->seat)<<','<<int(reply->move.from)<<','<<int(reply->move.to)<<']';
  else out<<"null";
  if (trace) out<<",\"continuation_seed\":"<<quote_json(std::to_string(start_seed))<<",\"frames\":["<<frames.str()<<']';
  out<<'}';
  return game.state.result;
}
inline int wdl(Result result,int team) {
  if (result==Result::Draw) return 0;
  return result==(team==0 ? Result::Team0Wins : Result::Team1Wins) ? 1 : -1;
}
inline void pair_flags(std::ostream& out,Result base,Result alternate,std::pair<Result,Result> control,int team) {
  const bool improves=alternate!=Result::Truncated && base!=Result::Truncated &&
      control.first!=Result::Truncated && control.second!=Result::Truncated &&
      wdl(alternate,team)>wdl(control.second,team) && wdl(base,team)<=wdl(control.first,team);
  if (improves) out<<"\"move_improves_only_with_continuation\"";
  if (base!=Result::Truncated && wdl(base,team)<1 && wdl(alternate,team)==1) {
    if (improves) out<<',';
    out<<"\"wins_only_with_continuation\"";
  }
}
inline void write_arms(std::ostream& out,const Options& opt,const Game& game,const LoadedOpeningPrior* weights,
                       bool archive,Continuation* continuation) {
  if (continuation) {
    continuation->team=team_of(opt.continue_seat==kNone ? game.state.to_move : opt.continue_seat,game.state.match);
    expect_value(continuation->team!=kNone,"continuation seat does not participate");
    out<<",\"continue_policy\":"<<quote_json(continuation->name)<<",\"continue_team\":"<<continuation->team
       <<",\"continue_prior_hash\":"<<quote_json(continuation->prior ? continuation->prior->fingerprint : "")
       <<",\"root_moves\":[["<<int(game.original.from)<<','<<int(game.original.to)<<']';
    for (const auto move:opt.moves) out<<",["<<int(move.from)<<','<<int(move.to)<<']';
    out<<']';
  }
  std::ostringstream paired;
  std::vector<std::pair<Result,Result>> controls;
  out<<",\"arms\":[";
  for (size_t arm=0;arm<=opt.moves.size();++arm) {
    out<<(arm ? ",[" : "[");
    if (continuation) paired<<(arm ? ",[" : "[");
    for (int i=0;i<opt.count;++i) {
      if (i) out<<',';
      auto rng=i==0 && !archive ? game.rng : Rng(mix_seed(game.seed,static_cast<uint64_t>(i+1)));
      if (!archive && (arm || i!=0 || continuation)) choose(game,weights,rng);
      const auto root_move=arm ? opt.moves[arm-1] : game.original;
      const auto base=continue_game(out,game,root_move,rng,weights,!archive && arm==0 && i==0,nullptr,bool(continuation));
      if (!continuation) continue;
      if (i) paired<<',';
      paired<<"{\"summary\":";
      const auto alternate=continue_game(paired,game,root_move,rng,weights,false,continuation,true);
      if (!arm) controls.emplace_back(base,alternate);
      paired<<",\"flags\":[";
      pair_flags(paired,base,alternate,controls[i],continuation->team);
      paired<<"]}";
    }
    out<<']';
    if (continuation) paired<<']';
  }
  out<<']';
  if (continuation) out<<",\"paired_arms\":["<<paired.str()<<']';
}
inline int run(int argc,char** argv) {
  if (argc==3 && std::string_view(argv[2])=="--help") { std::cout<<usage<<'\n'; return 0; }
  const auto opt=options(argc,argv);
  auto root=std::filesystem::absolute(argv[0]).parent_path();
  if (!std::filesystem::exists(root/"config")) root=root.parent_path();
  std::string body;
  try { body=read_text(opt.log); } catch (const std::runtime_error&) { throw std::runtime_error("cannot read branch input"); }
  if (body.compare(0,10,"QQGame JQS")==0) body=import_archive(ArchiveRows(std::move(body)),root);
  std::string_view text=body;
  const auto header=parse_json(std::string(next_line(text)));
  const bool archive=header.object.count("source_tape")!=0;
  expect_value(!archive || opt.continue_policy.empty(),"--continue-policy is only supported for self-play");
  auto policy=opt.policy,prior_path=opt.prior;
  if (archive && policy.empty()) {
    const auto active=root/"config/active_player.json";
    const auto profile=std::filesystem::exists(active) ? parse_json(read_text(active.string())) :
                       parse_json(R"({"policy":"flag-route-belief","prior":"c3"})");
    policy=profile.at("policy").str();
    const auto prior_id=profile.at("prior").str();
    expect_value(prior_id=="c3" || prior_id=="none","unknown active branch prior");
    if (prior_id=="c3" && prior_path.empty()) prior_path=(root/"data/derived/c3-human-layout-prior/marginal.json").string();
  }
  const auto prior=load_opening_prior(prior_path.empty() ? nullptr : prior_path.c_str());
  std::optional<Continuation> continuation;
  if (!opt.continue_policy.empty()) {
    const auto mode=simulation_policy(opt.continue_policy);
    expect_value(!mode.heuristic_seats || mode.heuristic_seats==(1<<kSeats)-1,
                 "use an all-seat heuristic for --continue-policy");
    continuation=Continuation{opt.continue_policy,mode,prior && mode.human_prior ? &*prior : nullptr};
  }
  const auto game=archive ? archive_game(body,header,opt,policy) :
      selfplay(text,header,opt,prior ? &*prior : nullptr,continuation ? &*continuation : nullptr);
  const auto weights=prior && (archive ? game.policy.human_prior : header.object.count("opening_prior_hash")!=0) ? &*prior : nullptr;
  for (const auto move:opt.moves) expect_value(is_legal(game.state,move),"illegal branch alternative");
  std::ostringstream out;
  out<<"{\"schema\":1,\"ply\":"<<opt.ply<<",\"seat\":"<<int(game.state.to_move)
     <<",\"quiet_clock\":"<<game.state.no_progress<<",\"seed\":"<<quote_json(std::to_string(game.seed))
     <<",\"rules_hash\":"<<quote_json(header.at("rules_hash").str())<<",\"observation_hash\":"<<quote_json(header.at("observation_hash").str())
     <<",\"prior_hash\":"<<quote_json(weights ? weights->fingerprint : "")<<",\"reproduced\":true";
  if (archive) {
    out<<",\"note\":\"续局由替代棋手完成，非原真人\",\"substitute_players\":[";
    for (int seat=0;seat<kSeats;++seat) out<<(seat ? "," : "")<<quote_json(game.policy.at(seat)==DecisionKind::Random ? "random" : game.name);
    out<<']';
  } else out<<",\"policy\":"<<quote_json(game.name)<<",\"suffix_byte_identical\":"<<(opt.count>0 ? "true" : "null");
  write_arms(out,opt,game,weights,archive,continuation ? &*continuation : nullptr);
  std::cout<<out.str()<<"}\n";
  return 0;
}
}
