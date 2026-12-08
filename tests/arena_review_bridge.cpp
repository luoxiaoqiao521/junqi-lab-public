#include "../sim/replay.h"
#include "../sim/arena_protocol.h"
#include "../sim/header.h"

namespace {
using namespace jq;

void emit(const Json& game,const State& opening,const Rules& rules,const std::string& rt,
          const std::string& ot,const int8_t layouts[kSeats][kPiecesPerSeat]) {
  auto state=opening;
  write_header(std::cout,0,rules,rt,ot,state.to_move,layouts);
  std::cout<<frame_json(state,nullptr,IdentityVisibility::OwnAndPublic)<<'\n';
  const auto& rows=game.at("events");
  expect_value(rows.type=='a',"expected public events");
  StepInfo last{};
  for (const auto& row:rows.array) {
    expect_value(state.result==Result::Ongoing && row.type=='a' && row.array.size()==8,"extra or invalid event");
    const int a=row.array[2].integer(),b=row.array[3].integer();
    expect_value(a>=0 && b>=0 && a<kNodes && b<kNodes,"invalid coordinates");
    const Move move{uint8_t(a),uint8_t(b)};
    expect_value(is_legal(state,move),"illegal recorded move");
    last=step(state,move,rules);
    std::ostringstream event;
    arena_event_json(event,arena_public_event(state.ply,last));
    expect_value(dump_json(row)==event.str(),"arena event differs from native adjudication");
    std::cout<<frame_json(state,&last,IdentityVisibility::OwnAndPublic,rules.eliminate_exhausted_movers)<<'\n';
  }
  expect_value(state.result!=Result::Ongoing,"unfinished match");
  const auto& result=game.at("result");
  const int v=int(state.result);
  expect_value(result.at("kind").str()==(v==4?"truncated":"natural") &&
               dump_json(result.at("winner"))==(v==1?"0":v==2?"1":"null") &&
               result.at("reason").str()==end_names[int(last.end_reason)],"incorrect terminal result");
}

int run(int argc,char** args) {
  expect_value(argc==6,"expected rules observation opening first game");
  const auto rt=dump_json(parse_json(read_text(args[1]))),ot=dump_json(parse_json(read_text(args[2])));
  Rules rules; std::string error;
  expect_value(parse_rules(rt,rules,error),"invalid rules");
  expect_value(validate_observation(ot,rules)==IdentityVisibility::OwnAndPublic,"expected four-dark observation");
  int8_t layouts[kSeats][kPiecesPerSeat]{};
  std::ifstream input(args[3]);
  for(auto& row:layouts) {
    for(auto& rank:row) {
      int r=-1; expect_value(bool(input>>r) && r>=Flag && r<RankCount,"invalid opening rank"); rank=int8_t(r);
    }
    expect_value(valid_layout(row),"illegal layout");
  }
  expect_value((input>>std::ws).eof(),"extra opening data");
  const int first=std::stoi(args[4]);
  expect_value(first>=0 && first<4,"invalid first actor");
  State state; init_state(state,layouts,first,rules);
  emit(parse_json(read_text(args[5])),state,rules,rt,ot,layouts);
  expect_value(bool(std::cout),"failed writing native tape");
  return 0;
}
}

int main(int argc,char** argv) {
  try {return run(argc,argv);}
  catch (const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}
}
