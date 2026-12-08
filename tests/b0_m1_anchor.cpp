// Trusted referee, public-only M1 seat and frozen-input parity fixtures.
#define main archived_m1_entry
#include "m1_prototype.cpp"
#undef main

namespace {
std::string seat_packet(const Game& g) {
  const auto d=seat_decision(g.state);
  const auto& h=g.history[d.observation.viewer].history();
  std::ostringstream out;
  auto s=arena_development_turn(d,{},1);
  s.pop_back();
  out<<s<<",\"type\":\"m1_turn\",\"moved\":";
  arena_numbers(out,h.moved.data(),kNodes);
  out<<",\"collision\":";arena_numbers(out,h.collision.data(),kNodes);
  out<<",\"excluded\":";arena_numbers(out,h.excluded.data(),kNodes);
  out<<",\"last\":"<<int(h.last_collision)<<",\"skip\":"<<int(h.skipped)
     <<",\"depart\":"<<int(h.departed)<<"}";
  return out.str();
}

PublicDecision seat_input(const Json& packet,const Rules& rules) {
  const auto view=arena_observation(packet);
  PublicHistory h;
  h.complete=true;
  for (auto key:{"moved","collision","excluded"})
    expect_value(packet.at(key).array.size()==kNodes,"invalid public history");
  for (int i=0;i<kNodes;++i) {
    h.moved[i]=packet.at("moved").array[i].integer()!=0;
    h.collision[i]=uint8_t(packet.at("collision").array[i].integer());
    h.excluded[i]=unsigned(packet.at("excluded").array[i].integer());
  }
  h.last_collision=uint8_t(packet.at("last").integer());
  h.skipped=uint8_t(packet.at("skip").integer());
  h.departed=uint8_t(packet.at("depart").integer());
  auto input=encode_public_decision(view,h,rules.ccw,PublicEncoding::TargetContext);
  const auto& legal=packet.at("legal").array;
  expect_value(legal.size()==input.legal.size(),"wire legal count differs");
  for (size_t i=0;i<legal.size();++i)
    expect_value(arena_move(legal[i])==input.legal[i],"wire legal order differs");
  return input;
}

std::string prediction_hash(const PublicDecision& d,const std::vector<float>& p) {
  auto h=fnv1a(d.board.data(),sizeof(d.board));
  for (const auto& action:d.action) h=fnv1a(action.data(),sizeof(action),h);
  for (auto m:d.legal) {const uint8_t pair[]={m.from,m.to};h=fnv1a(pair,sizeof(pair),h);}
  return std::to_string(fnv1a(p.data(),p.size()*sizeof(float),h));
}

void m1_seat(const Tower& policy,const Rules& rules) {
  const auto init=arena_read();
  const int actor=init.at("seat").integer();
  Rules effective;std::string error;
  const auto rule_text="{\"schema_version\":2,\"runnable\":true,\"experimental\":"+dump_json(init.at("rules"))+"}";
  expect_value(parse_rules(rule_text,effective,error) && rules_hash(effective)==rules_hash(rules) &&
               init.at("episode").integer()==1,"seat profile mismatch");
  for (;;) {
    const auto turn=arena_read();
    expect_value(turn.at("episode").integer()==1,"wrong episode");
    if (turn.at("type").str()=="match_end") return;
    expect_value(turn.at("type").str()=="m1_turn" && turn.at("actor").integer()==actor,"wrong M1 recipient");
    const auto d=seat_input(turn,rules);
    const auto p=policy_prediction(policy,d);
    const auto move=d.legal[w_best(p)];
    std::cout<<"{\"type\":\"act\",\"version\":1,\"episode\":1,\"actor\":"<<actor
             <<",\"ply\":"<<turn.at("ply").integer()<<",\"move\":["<<int(move.from)<<','<<int(move.to)
             <<"],\"decision_hash\":\""<<prediction_hash(d,p)<<"\"}"<<std::endl;
  }
}

struct Opening {
  int8_t layout[kSeats][kPiecesPerSeat]{};
  uint64_t fingerprint=0;
  explicit Opening(int seed) {
    Rng rng(seed);
    for (auto& row:layout) generate_layout(row,rng);
    for (const auto& row:layout) for (int rank:row) fingerprint=mix_seed(fingerprint,rank+1);
  }
  State start(int first_seat,const Rules& rules) const {
    State st;init_state(st,layout,first_seat,rules);return st;
  }
};

void swap_hidden(Opening& opening,int seat) {
  auto& row=opening.layout[seat];
  for (int a=0;a<kPiecesPerSeat;++a) for (int b=a+1;b<kPiecesPerSeat;++b) {
    if (row[a]<Platoon || row[b]<Platoon || row[a]==row[b]) continue;
    std::swap(row[a],row[b]);
    if (valid_layout(row)) return;
    std::swap(row[a],row[b]);
  }
  throw std::runtime_error("missing distinct private pair");
}

void native_parity(const Game& g,const Rules& rules,const Tower& policy) {
  const auto d=g.input(rules,g.state.to_move);
  const auto wire=seat_input(parse_json(seat_packet(g)),rules);
  expect_value(d.board==wire.board && d.action==wire.action && d.legal==wire.legal,"M1 input mismatch");
  const auto p=policy_prediction(policy,d),q=policy_prediction(policy,wire);
  expect_value(prediction_hash(d,p)==prediction_hash(wire,q) && w_best(p)==w_best(q),"M1 output mismatch");
}

void isolation(const Rules& rules,const Tower& policy) {
  for (int n=0;n<16;++n) {
    const int viewer=n%4;
    Opening opening(1112400+n);
    for (int seat:{viewer^1,viewer^2,viewer^3,viewer}) {
      auto alt=opening;
      swap_hidden(alt,seat);
      Game x(opening.start(viewer,rules)),y(alt.start(viewer,rules));
      if (seat==viewer) {
        expect_value(x.input(rules,viewer).board!=y.input(rules,viewer).board,"own-rank control unresponsive");
        continue;
      }
      for (int ply=0;ply<=8;++ply) {
        if (x.state.to_move==viewer) {
          native_parity(x,rules,policy);native_parity(y,rules,policy);
          expect_value(seat_packet(x)==seat_packet(y),"hidden swap changed public M1 packet");
        }
        if (ply==8) break;
        std::vector<Move> moves;legal_moves(x.state,moves);
        auto m=std::find_if(moves.begin(),moves.end(),[&](Move a){
          return x.state.seat_at[a.to]<0 && is_legal(y.state,a);
        });
        expect_value(m!=moves.end(),"missing matched prefix");
        x.apply(*m,rules);y.apply(*m,rules);
      }
    }
  }
  std::cout<<"{\"left_enemy\":16,\"ally\":16,\"right_enemy\":16,\"own_positive\":16}\n";
}

void play(const Rules& rules,const std::string& raw,const Tower& policy,int seed,int team) {
  Opening opening(seed);
  Game g(opening.start(seed%4,rules));
  arena_referee_init(g.state,rules,1,raw,"1111");
  std::array<size_t,kSeats> cursors{};
  std::vector<ArenaPublicEvent> events;
  std::array<int,kSeats> exits{};std::array<ExitReason,kSeats> causes{};
  EndReason end=EndReason::None;
  uint64_t trace=0;
  while (g.state.result==Result::Ongoing && g.state.ply<400) {
    const int s=g.state.to_move;
    const bool focal=team_of(s)==team;
    if (focal) std::cout<<seat_packet(g)<<std::endl;
    else {emit_turn(g.state,events,cursors[s],1);cursors[s]=events.size();}
    const auto act=arena_read();
    expect_value(act.at("episode").integer()==1 && act.at("ply").integer()==g.state.ply,"stale reply");
    const auto m=arena_move(act.at("move"));
    if (focal) {
      const auto d=g.input(rules,s);const auto p=policy_prediction(policy,d);
      expect_value(act.at("decision_hash").str()==prediction_hash(d,p) && m==d.legal[w_best(p)],"live M1 parity");
    }
    StepInfo info{};
    trace=mix_seed(trace,unsigned(m.from)*kNodes+m.to);
    events.push_back(g.apply(m,rules,&info));end=info.end_reason;
    for (int i=0;i<4;++i) if (info.exit_reason[i]!=ExitReason::None) {
      exits[i]=g.state.ply;causes[i]=info.exit_reason[i];
    }
  }
  std::cout<<"{\"type\":\"end\",\"score\":"<<points(g.state.result,team)<<",\"plies\":"<<g.state.ply
           <<",\"trace\":\""<<trace<<"\",\"opening\":\""<<opening.fingerprint<<"\",\"end\":\""
           <<(g.state.result==Result::Ongoing?"study_cap":end_names[int(end)])<<"\",\"exits\":";
  arena_numbers(std::cout,exits.data(),4);
  std::cout<<",\"causes\":[";
  for (int i=0;i<4;++i) std::cout<<(i?",\"":"\"")<<exit_names[int(causes[i])]<<'"';
  std::cout<<"],\"events\":[";
  for (size_t i=0;i<events.size();++i) {if (i) std::cout<<',';arena_event_json(std::cout,events[i]);}
  std::cout<<"]}"<<std::endl;
}
}
int main(int argc,char** argv) {
  try {
    expect_value(argc==4 || argc==6,"B0 mode rules frozen-M1 [seed team]");
    Rules rules;std::string error;const auto raw=read_text(argv[2]);
    expect_value(parse_rules(raw,rules,error),"invalid B0 rules");
    auto train=rules;train.marshal_reveals_flag=false;
    Model model;model_io(model,argv[3],rules_hash(train),false);
    const std::string mode=argv[1];
    if (mode=="gate") isolation(rules,model.policy);
    else if (mode=="seat") m1_seat(model.policy,rules);
    else if (mode=="match" && argc==6) play(rules,raw,model.policy,std::stoi(argv[4]),std::stoi(argv[5]));
    else throw std::runtime_error("unknown B0 mode");
    return 0;
  } catch(const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}
}
