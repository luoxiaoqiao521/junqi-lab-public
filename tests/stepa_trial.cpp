// Separate research driver; keep the frozen Wave 11 interpreter and players unchanged.
#define main previous_research_entry
#include "m1_prototype.cpp"
#undef main

namespace {
#include "stepa_forks.h"

struct AnchorHistory {
  std::array<size_t,4> cursor{};
  std::vector<ArenaPublicEvent> events;
  int external=0, first_exit=-1;
  ExitReason first_reason=ExitReason::None;
  EndReason ending=EndReason::None;
  Move opponent_move(const State& st,int episode) {
    const int actor=st.to_move;
    emit_turn(st,events,cursor[actor],episode);
    cursor[actor]=events.size();
    const auto act=arena_read();
    expect_value(act.at("episode").integer()==episode && act.at("ply").integer()==st.ply,"stale v3 action");
    ++external;
    return arena_move(act.at("move"));
  }
  void advance(WTable& table,Move move,int team,const Rules& rules) {
    auto& game=table.game;
    const auto before=observe(game.state,kNone);
    StepInfo detail{};
    events.push_back(game.apply(move,rules,&detail));
    const auto& e=events.back();
    table.shared.advance(before,observe(game.state,kNone),move,detail.outcome,detail.skipped_mask,detail.eliminated_mask,rules);
    for (int s=0;s<4;++s) {
      table.seats[s].record(observe(game.state,s),e,rules);
      if (first_exit<0 && team_of(s)==team && detail.exit_reason[s]!=ExitReason::None) {
        first_exit=game.state.ply;first_reason=detail.exit_reason[s];
      }
    }
    ending=detail.end_reason;
  }
};

void anchor_game(const Rules& rules,const std::string& raw,const StepModels& models,int seed,int team,int arm) {
  uint64_t opening=0,trace=0;
  WTable table(generated_start(seed,rules,opening));
  const auto& st=table.game.state;
  const int episode=1,mask=team==0?10:5;
  std::cout<<"{\"type\":\"continuation_start\",\"episode\":"<<episode<<",\"focal\":"<<team
           <<",\"recipients\":"<<mask<<",\"root_ply\":0,\"forced_first\":0}"<<std::endl;
  arena_referee_init(st,rules,episode,raw,"1111");
  AnchorHistory history;
  WStats stats;
  while (st.result==Result::Ongoing && st.ply<400) {
    const int actor=st.to_move;
    Move choice;
    if (team_of(actor)==team) {
      const auto in=table.game.input(rules,actor);
      const auto selected=focal_choice(observe(st,actor),in,table.seats[actor],table.shared,rules,models,arm,mix_seed(seed,st.ply),stats);
      choice=in.legal[selected.index];
    } else choice=history.opponent_move(st,episode);
    trace=mix_seed(trace,unsigned(choice.from)*kNodes+choice.to);
    history.advance(table,choice,team,rules);
  }
  std::cout<<"{\"type\":\"continuation_end\",\"episode\":"<<episode<<",\"score\":"<<points(st.result,team)
           <<",\"baseline\":-1,\"plies\":"<<st.ply<<",\"result\":"<<int(st.result)<<",\"trace\":\""<<trace
           <<"\",\"opening\":\""<<opening<<"\",\"first_exit\":"<<history.first_exit
           <<",\"exit_reason\":\""<<exit_names[int(history.first_reason)]<<"\",\"end_reason\":\""
           <<(st.result==Result::Ongoing?"study_cap":end_names[int(history.ending)])<<"\",\"external_turns\":"
           <<history.external<<",\"focal_teacher_turns\":0,\"focal_teacher_agreement\":0";
  w_stats(std::cout,stats);
  std::cout<<"}"<<std::endl;
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==9,"expected mode rules gen0 prior M1 seed team arm");
    Rules rules;std::string error;
    const auto raw=read_text(argv[2]);
    expect_value(parse_rules(raw,rules,error),"invalid rules");
    auto dark=rules;dark.marshal_reveals_flag=false;
    StepModels models{w_load(argv[3]),site_prior(argv[4]),{}};
    const int seed=std::stoi(argv[6]),team=std::stoi(argv[7]),arm=std::stoi(argv[8]);
    expect_value(team==0 || team==1,"invalid team");
    if (std::string(argv[1])=="audit") {
      model_io(models.m1,argv[5],rules_hash(dark),false);
      trace_forks(rules,models,seed,team);
    } else if (std::string(argv[1])=="anchor") anchor_game(rules,raw,models,seed,team,arm);
    else throw std::invalid_argument("invalid Step A mode");
    return 0;
  } catch (const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}
}
