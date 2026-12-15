#pragma once
#include "config.h"
#include "decision.h"
#include "opening_prior_file.h"
#include <filesystem>
#include <iostream>
#include <set>
namespace jq::ladder {
inline Observation empty_board(int turn) {
  Observation view{};
  view.viewer=view.turn=turn;
  std::fill_n(view.seats,kNodes,int8_t(kNone));
  return view;
}
inline void put(Observation& view,int node,int seat,int rank) {
  view.seats[node]=static_cast<int8_t>(seat);
  view.ranks[node]=static_cast<int8_t>(rank);
}
inline bool valid(const Observation& view,const Rules& rules) {
  int counts[kSeats][RankCount]{}; unsigned teams=0;
  for (int node=0;node<kNodes;++node) {
    const int seat=view.seat_at(node),rank=view.rank_at(node);
    if (seat==kNone) continue;
    if (++counts[seat][rank]>kRankCount[rank]) return false;
    if ((rank==Flag || rank==Mine) &&
        (Board::get().node(node).seat!=seat || !deployment_rank_allowed(node,rank))) return false;
    teams|=1u<<team_of(seat);
  }
  for (int seat=0;seat<kSeats;++seat)
    if (rules.flag_eliminates && !counts[seat][Flag] &&
        std::any_of(counts[seat],counts[seat]+RankCount,[](int n){return n>0;})) return false;
  return teams==3;
}
inline Observation read_position(const Json& doc) {
  auto view=empty_board(doc.at("turn").integer());
  for (const auto& piece:doc.at("pieces").array) {
    expect_value(piece.type=='a' && piece.array.size()==3,"expected [node, seat, rank]");
    const int node=piece.array[0].integer(),seat=piece.array[1].integer(),rank=piece.array[2].integer();
    expect_value(node>=0 && node<kNodes && participates(view.match,seat) && rank>=Flag &&
                 rank<RankCount && view.seat_at(node)==kNone,"invalid or duplicate piece");
    put(view,node,seat,rank);
  }
  return view;
}
inline std::vector<Move> wins(const State& board,const Rules& rules,const std::vector<Move>& legal) {
  std::vector<Move> result;
  const auto winner=team_of(board.to_move)==0 ? Result::Team0Wins : Result::Team1Wins;
  for (const auto move:legal) if (visible_result(board,move,rules)==winner) result.push_back(move);
  return result;
}
enum Case { LastFlag, LastMover, Multiple, FlagContinues, Delayed, CaseCount };
inline constexpr const char* categories[]{"last-flag","last-mover","multiple","flag-continues","L1-delayed"};
inline std::pair<Observation,Move> generate(Case kind,int seat,int rank,const Rules& rules,Rng& rng) {
  const auto& board=Board::get();
  auto view=empty_board(seat);
  const int ally=(seat+2)%kSeats, next=next_seat(seat,rules);
  const int enemy=kind==Delayed ? (next+2)%kSeats : next;
  const bool flag_target=kind!=LastMover && kind!=Delayed;
  const int col=1+2*static_cast<int>(rng.below(2)),side=col==1 ? 0 : 4;
  const int from=board.seat_node(enemy,4,flag_target ? col : side);
  const int to=board.seat_node(enemy,flag_target ? 5 : 3,flag_target ? col : side);
  for (int owner:{seat,ally,enemy,(enemy+2)%kSeats}) {
    if (owner!=seat && owner!=ally && owner!=enemy && kind!=FlagContinues && kind!=Delayed) continue;
    put(view,board.seat_node(owner,5,owner==enemy ? col : 1+2*static_cast<int>(rng.below(2))),owner,Flag);
  }
  put(view,from,seat,rank);
  put(view,flag_target ? board.seat_node(enemy,0,2) : to,enemy,Engineer);
  if (kind==Multiple) put(view,board.seat_node(enemy,5,2),seat,Company);
  if (kind==FlagContinues) put(view,board.seat_node((enemy+2)%kSeats,0,2),(enemy+2)%kSeats,Engineer);
  for (int owner:{seat,ally})
    for (int extra=static_cast<int>(rng.below(owner==seat && kind==Multiple ? 2 : 3))+(owner==ally);extra>0;) {
      const int node=static_cast<int>(rng.below(kNodes));
      if (view.seat_at(node)!=kNone || !can_leave_node(Company,node)) continue;
      const int filler=board.node(node).seat==owner && deployment_rank_allowed(node,Mine) ? Mine : Company;
      put(view,node,owner,filler);
      --extra;
    }
  return {view,{static_cast<uint8_t>(from),static_cast<uint8_t>(to)}};
}
inline bool covers(Case kind,State board,Move move,const Rules& rules,const std::vector<Move>& winning) {
  if (kind==Multiple) return winning.size()>1 && std::count(winning.begin(),winning.end(),move)>0;
  const int defender=board.seat_at[move.to];
  const auto event=step(board,move,rules);
  if (kind==LastFlag || kind==LastMover)
    return winning.size()==1 && winning.front()==move &&
           event.exit_reason[defender]==(kind==LastFlag ? ExitReason::FlagRemoved : ExitReason::NoLegalMove);
  if (!winning.empty() || board.result!=Result::Ongoing) return false;
  if (kind==FlagContinues)
    return event.exit_reason[defender]==ExitReason::FlagRemoved && !board.out[(defender+2)%kSeats];
  std::vector<Move> replies;
  legal_moves(board,replies);
  return board.to_move==(event.seat+2)%kSeats && board.seat_at[move.to]!=defender &&
         !wins(board,rules,replies).empty();
}

enum RiskCase { ExposedFlag, VacatedBlocker, RetreatToCamp, AlreadyLost, RiskCaseCount };
inline constexpr const char* risk_categories[]{"exposed-flag","vacated-blocker","retreat-to-camp","already-lost"};

inline std::pair<Observation,Move> generate_risk(RiskCase kind,int seat,int rank,const Rules& rules,Rng& rng) {
  const auto& board=Board::get();
  auto view=empty_board(seat);
  const int enemy=next_seat(seat,rules), mirror=4*static_cast<int>(rng.below(2));
  const auto point=[&](int owner,int row,int col) {return board.seat_node(owner,row,std::abs(col-mirror));};
  put(view,point(seat,5,kind==VacatedBlocker?3:1),seat,Flag);
  put(view,point(enemy,5,1),enemy,Flag);
  int from=point(seat,4,2), to=point(seat,3,2);
  if (kind==VacatedBlocker) {
    from=point(seat,4,1); to=point(seat,5,1);
    put(view,point(seat,4,3),seat,Company);
    put(view,point(seat,4,0),enemy,Marshal);
  } else if (kind==AlreadyLost) {
    from=point(enemy,4,1); to=point(enemy,5,1);
    put(view,point(seat,4,1),enemy,Engineer);
    put(view,point((enemy+2)%kSeats,5,1),(enemy+2)%kSeats,Flag);
    put(view,point((enemy+2)%kSeats,1,2),(enemy+2)%kSeats,Company);
  } else {
    put(view,point(seat,kind==ExposedFlag?5:4,kind==ExposedFlag?2:1),enemy,Engineer);
    if (kind==RetreatToCamp) to=point(seat,3,1);
    put(view,point(seat,1,2),seat,Company);
  }
  put(view,from,seat,rank);
  for (int extra=1+static_cast<int>(rng.below(3));extra>0;) {
    const int node=point(enemy,static_cast<int>(rng.below(5)),static_cast<int>(rng.below(5)));
    if (view.seat_at(node)!=kNone) continue;
    put(view,node,enemy,Platoon+static_cast<int>(rng.below(3)));
    --extra;
  }
  return {view,{static_cast<uint8_t>(from),static_cast<uint8_t>(to)}};
}

struct Judgment {
  std::vector<Move> winning;
  std::optional<Move> selected;
  bool passed=false;
  std::optional<LossRisk> risk;
  std::vector<Move> eligible;
};
inline Judgment judge(const State& board,const Rules& rules,SimulationPolicy policy,const OpeningPrior* prior,
                      int seed,const std::vector<Move>& legal,std::vector<Move> winning,bool second=false) {
  const auto view=observe(board,board.to_move,IdentityVisibility::AllIdentities);
  Rng rng(static_cast<uint64_t>(seed));
  Move move;
  const OpeningMarks marks(view,false);  // A standalone position carries no opening history.
  Judgment result{std::move(winning),{},false,{}, {}};
  if (DecisionScorer(view,rules,policy,&marks,prior).choose(rng,move)) result.selected=move;
  result.passed=result.selected && std::count(legal.begin(),legal.end(),move)>0 &&
                (result.winning.empty() || std::count(result.winning.begin(),result.winning.end(),move)>0);
  if (second && result.winning.empty()) {
    result.eligible=legal;
    result.risk=retain_best_risk(view,rules,result.eligible);
    result.passed=result.passed && std::count(result.eligible.begin(),result.eligible.end(),move)>0;
  }
  return result;
}
inline void minimize(Observation& view,Judgment& verdict,const Rules& rules,SimulationPolicy policy,
                     const OpeningPrior* prior,int seed,bool second=false) {
  for (int node=0;node<kNodes;++node) {
    if (view.seat_at(node)==kNone) continue;
    auto cut=view;
    put(cut,node,kNone,Unknown);
    const auto board=visible_terminal_board(cut);
    if (!board || !valid(cut,rules)) continue;
    std::vector<Move> legal;
    legal_moves(*board,legal);
    if (legal.empty()) continue;
    auto result=judge(*board,rules,policy,prior,seed,legal,wins(*board,rules,legal),second);
    if (!result.passed && bool(result.risk)==bool(verdict.risk)) {
      view=cut; verdict=std::move(result); node=-1;
    }
  }
}
inline std::string action(std::optional<Move> move) {
  return move ? "["+std::to_string(move->from)+","+std::to_string(move->to)+"]" : "null";
}
inline void report(std::ostream& out,const Observation& view,const Judgment& result) {
  out<<",\"turn\":"<<view.turn<<",\"pieces\":[";
  bool comma=false;
  for (int node=0;node<kNodes;++node) if (view.seat_at(node)!=kNone) {
    out<<(comma ? ",[" : "[")<<node<<','<<view.seat_at(node)<<','<<view.rank_at(node)<<']';
    comma=true;
  }
  out<<"],\"selected\":"<<action(result.selected)<<",\"winning\":[";
  for (size_t i=0;i<result.winning.size();++i) out<<(i ? "," : "")<<action(result.winning[i]);
  out<<']';
  if (result.risk) {
    out<<",\"risk\":"<<static_cast<int>(*result.risk)<<",\"already_lost\":"
       <<(*result.risk==LossRisk::Safe ? "false" : "true")<<",\"eligible\":[";
    for (size_t i=0;i<result.eligible.size();++i) out<<(i ? "," : "")<<action(result.eligible[i]);
    out<<']';
  }
  out<<",\"passed\":"<<(result.passed ? "true" : "false")<<"}\n";
}
inline int run_panel(const Json* position,const Rules& rules,SimulationPolicy policy,const OpeningPrior* weights,
                     int seed,int count,bool second,const std::string& metadata) {
  const bool custom=position!=nullptr;
  Rng rng(static_cast<uint64_t>(seed));
  std::set<uint64_t> seen; int attempts=0;
  for (int seq=0;seq<count;) {
    const int kinds=second ? int(RiskCaseCount) : int(CaseCount);
    const int kind=seq%kinds, seat=(seq/kinds)%kSeats,rank=Bomb+(seq/(kinds*kSeats))%(RankCount-Bomb);
    expect_value(attempts++<1024,"ladder generator could not cover the requested case within 1024 attempts");
    auto [view,move]=custom ? std::make_pair(read_position(*position),Move{}) : second ?
        generate_risk(static_cast<RiskCase>(kind),seat,rank,rules,rng) : generate(static_cast<Case>(kind),seat,rank,rules,rng);
    const auto board=visible_terminal_board(view);
    std::vector<Move> legal;
    if (board && valid(view,rules)) legal_moves(*board,legal);
    if (custom) expect_value(!legal.empty(),"invalid position or no legal move for the acting seat");
    if (legal.empty()) continue;
    auto winning=wins(*board,rules,legal);
    if (!custom && std::count(legal.begin(),legal.end(),move)==0) continue;
    if (!custom && !second && !covers(static_cast<Case>(kind),*board,move,rules,winning)) continue;
    if (!custom && second && !winning.empty()) continue;
    auto result=judge(*board,rules,policy,weights,seed,legal,std::move(winning),second);
    if (!custom && second) {
      std::vector<Move> replies;
      if (kind==AlreadyLost ? result.risk!=LossRisk::Reply || loss_risk(*board,move,rules,replies)!=LossRisk::Immediate :
          result.risk!=LossRisk::Safe || loss_risk(*board,move,rules,replies)!=LossRisk::Reply) continue;
    }
    if (!custom && !seen.insert(state_hash(*board)).second) continue;
    report(std::cout<<metadata<<",\"seq\":"<<seq<<",\"category\":"<<quote_json(custom ? "custom" : second ? risk_categories[kind] : categories[kind])
           <<",\"case_move\":"<<action(custom ? std::nullopt : std::optional<Move>(move)),view,result);
    if (result.passed) { ++seq; attempts=0; continue; }
    minimize(view,result,rules,policy,weights,seed,second);
    constexpr auto file="ladder-counterexample.json";
    expect_value(!std::filesystem::exists(file),"counterexample output exists");
    std::ofstream out(file,std::ios::binary);
    report(out<<metadata,view,result);
    expect_value(bool(out.flush()),"could not save ladder counterexample");
    return 1;
  }
  return 0;
}

inline int run(int argc,char** argv) {
  constexpr auto usage="Usage: junqi ladder [--position FILE | --generate COUNT [--rules FILE]] [--level 1|2] [--seed N] [--policy NAME] [--prior FILE]";
  if (argc==3 && std::string(argv[2])=="--help") { std::cout<<usage<<'\n'; return 0; }
  std::map<std::string,const char*> opts;
  for (int i=2;i<argc;i+=2) {
    const std::string key=argv[i];
    expect_value(i+1<argc && (key=="--position" || key=="--generate" || key=="--seed" ||
                 key=="--policy" || key=="--prior" || key=="--level" || key=="--rules") && opts.emplace(key,argv[i+1]).second,usage);
  }
  const bool custom=opts.count("--position")!=0;
  expect_value(!custom || (!opts.count("--generate") && !opts.count("--rules")),usage);
  const auto doc=custom ? parse_json(read_text(opts.at("--position"))) : Json{};
  const auto seed=opts.count("--seed") ? parse_json(opts.at("--seed")).integer() : doc.object.count("seed") ? doc.at("seed").integer() : 20261208;
  const auto count=custom ? 1 : parse_json(opts.count("--generate") ? opts.at("--generate") : "10000").integer();
  const std::string level=opts.count("--level") ? opts.at("--level") : "1";
  expect_value(level=="1" || level=="2",usage);
  const bool second=level=="2";
  const auto path=custom ? doc.at("rules").str() : opts.count("--rules") ? opts.at("--rules") :
                  second ? "config/ruleset-selfplay-cw-v2.json" : "config/ruleset-cw-v2.json";
  const std::string name=opts.count("--policy") ? opts.at("--policy") : doc.object.count("policy") ? doc.at("policy").str() : "flag-route";
  const auto policy=simulation_policy(name=="heuristic-3" ? "heuristic-3-all" : name);
  const auto prior=load_opening_prior(opts.count("--prior") ? opts.at("--prior") : nullptr);
  expect_value(seed>=0 && count>0 && count<=1000000 && !policy.search && (!prior || policy.human_prior),usage);
  Rules rules; std::string error;
  if (!parse_rules(read_text(path),rules,error)) throw std::runtime_error(error);
  const auto config=match_observation_config(read_text(rules.marshal_reveals_flag ? "config/observation-reveal.json" :
                                                        "config/observation.json"),rules,IdentityVisibility::AllIdentities);
  const auto metadata="{\"schema\":1,\"engine\":\"junqi-mvp-1\",\"rules\":"+quote_json(path)+
    ",\"rules_hash\":\""+std::to_string(rules_hash(rules))+"\",\"observation_hash\":\""+
    std::to_string(fnv1a(config.data(),config.size()))+"\",\"seed\":"+std::to_string(seed)+
    ",\"policy\":"+quote_json(name)+",\"prior_hash\":"+quote_json(prior ? prior->fingerprint : "");
  const auto* weights=prior ? &prior->weights : nullptr;
  return run_panel(custom ? &doc : nullptr,rules,policy,weights,seed,count,second,metadata);
}
}
