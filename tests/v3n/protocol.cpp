#include "../../sim/arena_protocol.h"
#include "../../sim/private_player.h"

namespace {
using namespace jq;

std::vector<PrivatePublicEvent> events(const Json& message,int& cursor) {
  std::vector<PrivatePublicEvent> result;
  for (const auto& event:message.at("events").array) {
    expect_value(event.type=='a' && event.array.size()==8,"invalid v3n event width");
    const auto& fields=event.array;
    const int ply=fields[0].integer(),actor=fields[1].integer();
    const int from=fields[2].integer(),to=fields[3].integer(),outcome=fields[4].integer();
    const int revealed=fields[5].integer(),retired=fields[6].integer(),skipped=fields[7].integer();
    expect_value(ply==cursor+1 && actor>=0 && actor<kSeats && from>=0 && from<kNodes &&
                 to>=0 && to<kNodes && outcome>=0 && outcome<=3 && revealed>=0 && revealed<16 &&
                 retired>=0 && retired<16 && skipped>=0 && skipped<16,"invalid v3n event");
    cursor=ply;
    result.push_back({ply,actor,{uint8_t(from),uint8_t(to)},Outcome(outcome),
                      uint8_t(revealed),uint8_t(retired),uint8_t(skipped)});
  }
  expect_value(cursor==message.at("ply").integer(),"v3n event cursor mismatch");
  return result;
}

void run() {
  const auto init=arena_read();
  const int seat=init.at("seat").integer(),episode=init.at("episode").integer();
  expect_value(init.at("type").str()=="init" && init.at("version").integer()==1 &&
      !init.object.count("own_opening") && !init.object.count("own_openings") && seat>=0 && seat<kSeats &&
      init.at("match_kind").str()=="four-dark" &&
      init.at("observation").str()=="own-and-public-result-only","invalid v3n protocol init");
  Rules rules;
  std::string error;
  if (!parse_rules("{\"schema_version\":2,\"runnable\":true,\"experimental\":"+
                  dump_json(init.at("rules"))+"}",rules,error)) throw std::runtime_error(error);
  const std::array<int,kSeats> order{0,next_seat(0,rules),2,next_seat(2,rules)};
  const int budget=init.at("budget_ms").integer();
  expect_value(budget==1000,"unexpected v3n budget");
  const auto session=make_private_session({seat,rules,order,budget});
  expect_value(bool(session),"private player unavailable");
  int cursor=0;
  for (;;) {
    const auto turn=arena_read();
    expect_value(turn.at("episode").integer()==episode && turn.at("version").integer()==1,"invalid v3n episode");
    const auto public_events=events(turn,cursor);
    if (turn.at("type").str()=="match_end") return;
    const auto view=arena_observation(turn);
    expect_value(turn.at("type").str()=="turn" && view.viewer==seat,"wrong v3n actor");
    const auto move=session->choose(view,public_events);
    std::cout<<"{\"type\":\"act\",\"version\":1,\"episode\":"<<episode<<",\"actor\":"<<seat
             <<",\"ply\":"<<view.ply<<",\"move\":["<<int(move.from)<<','<<int(move.to)<<"]}"<<std::endl;
  }
}
}

int main() {
  try { run(); }
  catch (const std::exception& error) { std::cerr<<error.what()<<'\n'; return 1; }
}
