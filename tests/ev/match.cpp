#include "../../sim/decision.h"
#include "../../core/layout.h"
#include "../v3m/native.h"
#include "../full_information_fixtures.h"
#include "overrides.h"
#include <iostream>

namespace ev {
constexpr auto full=IdentityVisibility::AllIdentities;
const auto heuristic=simulation_policy("heuristic-3-all");

struct Opening {
  int8_t ranks[kSeats][kPiecesPerSeat]{};
  uint64_t layout=0;
  int first;

  Opening(uint64_t seed,const Rules& rules) {
    Rng rng(seed);
    for (auto& seat:ranks) {
      generate_layout(seat,rng);
      for (const auto rank:seat) layout=mix_seed(layout,rank+1);
    }
    first=rules.random_first_seat ? int(rng.below(kSeats)) : 0;
  }

  State rotate(int rotation,const Rules& rules) const {
    int8_t rotated[kSeats][kPiecesPerSeat]{};
    for (int seat=0;seat<kSeats;++seat)
      std::copy_n(ranks[seat],kPiecesPerSeat,rotated[(seat+rotation)%kSeats]);
    State state;
    init_state(state,rotated,(first+rotation)%kSeats,rules);
    return state;
  }
};

struct End {
  Result result;
  int ply;
  EndReason reason;
  void write() const { std::cout<<'['<<int(result)<<','<<ply<<','<<int(reason)<<']'; }
};

void move_json(Move move) { std::cout<<'['<<int(move.from)<<','<<int(move.to)<<']'; }

struct Diagnostic {
  int ply, actor, rank, distance;
  const char* timing;
  const char* v3_action;
  Move old, chosen, v3;

  Diagnostic(const Decision& d,Move baseline,Move actual,Move native)
      : ply(d.view.ply), actor(d.view.turn), rank(-1), distance(-2),
        timing("other"), v3_action("quiet"), old(baseline), chosen(actual), v3(native) {
    if (is_intruder(d.view,chosen.to)) {
      rank=d.view.rank_at(chosen.to);
      distance=flag_distance(d.view,chosen.to);
      timing=d.first_bomb && d.first_bomb->to==chosen.to ? "first" : "later";
    }
    if (d.view.seat_at(v3.to)>=0) {
      if (rank<0 || v3.to!=chosen.to) v3_action="other_capture";
      else v3_action=d.view.rank_at(v3.from)==Bomb ? "bomb_intruder" : "other_hit_intruder";
    }
  }

  void write() const {
    std::cout<<"{\"ply\":"<<ply<<",\"actor\":"<<actor<<",\"rank\":"<<rank
             <<",\"flag_distance\":"<<distance<<",\"timing\":\""<<timing
             <<"\",\"v3_action\":\""<<v3_action<<"\",\"old\":";
    move_json(old);
    std::cout<<",\"next\":";
    move_json(chosen);
    std::cout<<",\"v3\":";
    move_json(v3);
    std::cout<<'}';
  }
};

struct Panel {
  int decisions=0, eligible=0, changed=0, p17=0, p18=0;
  std::vector<Diagnostic> changes;
  void record(const Decision& decision,Move base,Move chosen,Move v3,bool eligible_override) {
    ++decisions;
    eligible+=eligible_override;
    p18+=decision.first_bomb.has_value();
    if (!(chosen==base)) {
      ++changed;
      changes.emplace_back(decision,base,chosen,v3);
    }
  }

  void write() const {
    std::cout<<"{\"decisions\":"<<decisions<<",\"eligible\":"<<eligible<<",\"changed\":"<<changed
             <<",\"p17\":"<<p17<<",\"p18\":"<<p18<<",\"changes\":[";
    bool comma=false;
    for (const auto& change:changes) {
      if (std::exchange(comma,true)) std::cout<<',';
      change.write();
    }
    std::cout<<"]}";
  }
};

struct Game {
  State state;
  v3m::NativeLineup players;
  Arrival arrival;
  EndReason reason=EndReason::None;

  Game(State root,const Rules& rules) : state(root), players(true,rules) {}
  Observation view() const { return observe(state,state.to_move,full); }
  End end() const { return {state.result,state.ply,reason}; }

  void play(Move move,const Rules& rules,Panel* panel=nullptr) {
    expect_value(is_legal(state,move),"EV illegal move");
    const int rank=state.rank_at[move.from];
    const auto event=step(state,move,rules);
    players.observe(state.ply,event);
    reason=event.end_reason;
    const auto after=view();
    arrival.observe(event,after);
    if (panel && rank>=Brigade && event.outcome==Outcome::AttackerWins && state.result==Result::Ongoing) {
      // P17's legal landing-square reply classes, measured when the capture is chosen.
      std::vector<Move> legal;
      for (int enemy=0;enemy<kSeats;++enemy) {
        if (after.team(enemy)==after.team(event.seat)) continue;
        gen_moves(after,enemy,legal);
        for (const auto reply:legal) {
          if (reply.to!=move.to) continue;
          const int attacker=after.rank_at(reply.from);
          const auto collision=resolve(attacker,rank,rules);
          if ((attacker==Bomb && collision==Outcome::BothRemoved) ||
              (attacker>rank && collision==Outcome::AttackerWins) ||
              (attacker==rank && collision==Outcome::BothRemoved)) {
            ++panel->p17;
            return;
          }
        }
      }
    }
  }

  void finish(const Rules& rules,const Arm& base,const Arm& treatment,int team,Panel* panel=nullptr) {
    while (state.result==Result::Ongoing) {
      const auto observation=view();
      const auto old=players.choose(observation);
      const auto bomb=first_bomb(observation,arrival.reply(observation));
      const Decision decision{observation,rules,bomb};
      const auto baseline=select(base,decision).value_or(old);
      const bool treated=observation.team(observation.turn)==team;
      const auto proposed=treated ? select(treatment,decision) : std::nullopt;
      const auto chosen=treated ? proposed.value_or(old) : baseline;
      if (panel && treated) panel->record(decision,baseline,chosen,old,proposed.has_value());
      play(chosen,rules,treated ? panel : nullptr);
    }
  }
};

End heuristic_leg(State state,Move root,const Rules& rules,uint64_t key) {
  std::array<Rng,kSeats> streams{Rng(mix_seed(key,1)),Rng(mix_seed(key,2)),
                                Rng(mix_seed(key,3)),Rng(mix_seed(key,4))};
  auto event=step(state,root,rules);
  while (state.result==Result::Ongoing) {
    const auto view=observe(state,state.to_move,full);
    Move move;
    expect_value(game_scorer(view,rules,heuristic,nullptr,nullptr,full)
                 .choose(streams[state.to_move],move),"EV heuristic move failed");
    event=step(state,move,rules);
  }
  return {state.result,state.ply,event.end_reason};
}

void paired_root(const Game& game,const Decision& d,Move old,Move next,
                 const Arm& base,uint64_t seed,int repeats) {
  std::cout<<"{\"ply\":"<<d.view.ply<<",\"actor\":"<<d.view.turn<<",\"rank\":"<<d.view.rank_at(next.to)
           <<",\"first_response\":"<<(d.first_bomb && d.first_bomb->to==next.to)
           <<",\"old\":";
  move_json(old);
  std::cout<<",\"next\":";
  move_json(next);
  Game alternative=game;
  alternative.play(next,d.rules);
  alternative.finish(d.rules,base,base,-1);
  std::cout<<",\"native\":";
  alternative.end().write();
  std::cout<<",\"heuristic\":[";
  for (int k=0;k<repeats;++k) {
    if (k) std::cout<<',';
    const auto key=mix_seed(seed,mix_seed(game.state.ply,k));
    std::cout<<'[';
    heuristic_leg(game.state,old,d.rules,key).write();
    std::cout<<',';
    heuristic_leg(game.state,next,d.rules,key).write();
    std::cout<<']';
  }
  std::cout<<"]}";
}

void divergence(const Opening& opening,const Rules& rules,const Arm& base,const Arm& treatment,
                uint64_t seed,int repeats,int teams,bool panel_only) {
  Game game(opening.rotate(0,rules),rules);
  Panel panel;
  bool comma=false;
  std::cout<<",\"roots\":[";
  while (game.state.result==Result::Ongoing) {
    const auto view=game.view();
    const auto v3=game.players.choose(view);
    const auto bomb=first_bomb(view,game.arrival.reply(view));
    const Decision d{view,rules,bomb};
    const auto old=select(base,d).value_or(v3);
    const bool counted=(teams & (1<<view.team(view.turn)))!=0;
    if (counted) {
      const auto proposed=select(treatment,d);
      const auto next=proposed.value_or(v3);
      panel.record(d,old,next,v3,proposed.has_value());
      if (!panel_only && !(old==next)) {
        if (std::exchange(comma,true)) std::cout<<',';
        paired_root(game,d,old,next,base,seed,repeats);
      }
    }
    game.play(old,rules,counted ? &panel : nullptr);
  }
  std::cout<<"],\"end\":";
  game.end().write();
  std::cout<<",\"panel\":";
  panel.write();
}

void whole(const Opening& opening,const Rules& rules,const Arm& base,const Arm& treatment,int team) {
  std::cout<<",\"rotations\":[";
  for (int rotation=0;rotation<kSeats;++rotation) {
    if (rotation) std::cout<<',';
    const auto state=opening.rotate(rotation,rules);
    Game off(state,rules), on(state,rules);
    Panel panel;
    off.finish(rules,base,base,-1);
    on.finish(rules,base,treatment,team,&panel);
    std::cout<<"{\"rotation\":"<<rotation<<",\"first\":"<<int(state.to_move)<<",\"off\":";
    off.end().write();
    std::cout<<",\"on\":";
    on.end().write();
    std::cout<<",\"panel\":";
    panel.write();
    std::cout<<'}';
  }
  std::cout<<']';
}

Arm parse_arm(std::string text) {
  Arm arm;
  size_t offset=0;
  while (offset<text.size()) {
    const size_t end=text.find(',',offset);
    const auto name=text.substr(offset,end==std::string::npos ? end : end-offset);
    const auto found=std::find_if(std::begin(registry),std::end(registry),
                                 [&](const auto& item) { return item.first==name; });
    expect_value(found!=std::end(registry),"EV unknown rule");
    expect_value(name!="proof_full" || arm.empty(),"EV proof_full must come first");
    arm.push_back(found->second);
    if (end==std::string::npos) break;
    offset=end+1;
  }
  return arm;
}

void controls(const Rules& rules) {
  auto state=c5::known_win();
  c5::put(state,0,2,c5::point(0,4,0),Bomb);
  c5::put(state,1,2,c5::point(0,4,1),Division);
  const auto view=observe(state,0,full);
  const auto proof=full_proof_move(state,rules);
  const auto guard=intruder_guard::pick(view);
  expect_value(proof && guard && !(proof==guard),"EV fixture requires two distinct overrides");
  const Decision d{view,rules,guard};
  expect_value(select(parse_arm("proof_full,intruder_bomb"),d)==proof &&
               select(parse_arm("intruder_bomb"),d)==guard &&
               select(parse_arm("intruder_bomb_first"),d)==guard,
               "EV product proof or override priority differs");
  expect_value(!select(parse_arm("intruder_bomb_first"),{view,rules,{}}),
               "EV first-response rule fired without an arrival");
  Arrival arrival;
  arrival.observe({*proof,1,Outcome::Move,0,0},view);
  expect_value(arrival.reply(view)==-1,"EV unrelated move created an arrival");
  const Move intrusion{proof->from,guard->to};
  arrival.observe({intrusion,1,Outcome::Move,0,0},view);
  expect_value(first_bomb(view,arrival.reply(view))==guard && arrival.reply(view)==-1,
               "EV first response was not consumed once");
  const auto near=parse_arm("intruder_bomb_first_or_near");
  expect_value(select(near,{view,rules,{}})==guard,"EV missed the near-flag later response");
  auto no_flag=view;
  no_flag.ranks[c5::point(0,5,1)]=Regiment;
  expect_value(!select(near,{no_flag,rules,{}}) && select(near,{no_flag,rules,guard})==guard,
               "EV later rule must require flag distance, while first response remains eligible");
  std::cout<<"PASS EV override controls\n";
}
}

int main(int argc,char** argv) {
  using namespace ev;
  try {
    if (argc==3 && std::string_view(argv[2])=="controls") {
      Rules rules;
      std::string error;
      expect_value(parse_rules(read_text(argv[1]),rules,error),"EV controls rules failed");
      controls(rules);
      return 0;
    }
    expect_value(argc==8,"usage: ev RULES MODE SEED K BASE_OVERRIDES TREATMENT_OVERRIDES TEAM_MASK");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error) && !rules.ccw && !rules.marshal_reveals_flag,
                 "EV requires clockwise, no-reveal rules");
    const std::string_view mode=argv[2];
    const auto seed=std::stoull(argv[3]);
    const auto repeats=std::stoi(argv[4]);
    const auto base=parse_arm(argv[5]), treatment=parse_arm(argv[6]);
    const auto teams=std::stoi(argv[7]);
    expect_value(repeats>0 && teams>=1 && teams<=3,"EV invalid K or team mask");
    const Opening opening(seed,rules);
    std::cout<<"{\"layout\":\""<<opening.layout<<"\",\"first\":"<<opening.first;
    if (mode=="whole") {
      expect_value(teams!=3,"EV whole requires a single treatment team");
      whole(opening,rules,base,treatment,teams-1);
    } else if (mode=="divergence" || mode=="panel") {
      divergence(opening,rules,base,treatment,seed,repeats,teams,mode=="panel");
    } else throw std::invalid_argument("invalid EV mode");
    std::cout<<"}\n";
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
