#pragma once
#include "engine.h"

namespace hg1 {
// Reversible moves into empty camps exercise a full forced draw without using
// any archive fixture. The two encodings use different grid conventions.
struct Fixture {
  Layouts layouts{};
  std::vector<QhEvent> events;
  std::string tape=std::string(412,'\0');

  Fixture(const Profile& profile) {
    Rng rng(1501);
    const auto& board=Board::get();
    tape.replace(0,10,"QQGame JQS");
    for(int s=0;s<kSeats;++s) {
      generate_layout(layouts[s],rng);
      const int block=60+88*((s+3)%kSeats);
      tape[block-28]=char(s);
      for(int k=0;k<kPiecesPerSeat;++k) {
        const auto& node=board.node(layout_slot_node(s,k));
        const int rank=layouts[s][k];
        tape[block+5*node.r+4-node.c]=char(rank<3?rank+2:16-rank);
      }
    }
    State game=profile.initial(layouts,0);
    while(game.result==Result::Ongoing) {
      const int s=game.to_move;
      int a=board.seat_node(s,0,1),b=board.seat_node(s,1,1);
      if(game.seat_at[a]==kNone) std::swap(a,b);
      const Move move{uint8_t(a),uint8_t(b)};
      expect_value(is_legal(game,move),"fixture setup");
      const auto& from=board.node(a);
      const auto& to=board.node(b);
      events.push_back({from.gc,from.gr,to.gc,to.gr});
      tape.append({95,0,char(from.gc),char(16-from.gr),char(to.gc),char(16-to.gr),0,0,0,0});
      step(game,move,profile.rules);
    }
    expect_value(game.result==Result::Draw && game.ply==71,"fixture draw");
    tape.append({'\xf5',5,0,2,0,0,0,0,0,0});
    tape[26]=char(events.size()+1);
  }
};

inline void fixtures(const Profile& profile) {
  const Fixture f(profile);
  const auto g=qq(ArchiveRows(f.tape),profile);
  const auto h=qh(f.layouts,f.events,profile);
  expect_value(g.ok() && h.ok() && g.rows==h.rows && g.rows.size()==71*row_size,"round trip");
  auto tape=f.tape;
  tape[413]=1;
  expect_value(qq(ArchiveRows(tape),profile).issue=="collision","wrong collision accepted");
  tape=f.tape;
  --tape[26];
  const auto missing=qq(ArchiveRows(tape),profile);
  expect_value(missing.rows.empty() && missing.issue=="missing_end","missing end accepted");
  tape.erase(412+70*10,10);
  const auto early=qq(ArchiveRows(tape),profile);
  expect_value(early.archive_end && early.rows.empty() && early.issue=="draw_mismatch","early draw accepted");
  tape=f.tape;
  tape.insert(422,{'\xf5',2,3,0,2,0,0,0,0,0});
  ++tape[26];
  expect_value(qq(ArchiveRows(tape),profile).issue=="recorded_skip","external skip accepted");
  tape.replace(422,10,{'\xf5',3,1,4,3,0,0,0,0,0});
  expect_value(qq(ArchiveRows(tape),profile).issue=="other_retirement","external retirement accepted");
  auto events=f.events;
  events.pop_back();
  expect_value(qh(f.layouts,events,profile).issue=="nonterminal","prefix accepted");
  events.push_back({255,0,0,0});
  expect_value(qh(f.layouts,events,profile).issue=="unknown_control","control accepted");
  events[1]=events[0];
  expect_value(!qh(f.layouts,events,profile).ok(),"bad move accepted");
  // Replace every other seat's entire deployment, including the partner.
  Layouts altered{};
  Rng rng(4101);
  for(int viewer=0;viewer<kSeats;++viewer) {
    for(int s=0;s<kSeats;++s) {
      if(s==viewer) std::copy_n(f.layouts[s],kPiecesPerSeat,altered[s]);
      else generate_layout(altered[s],rng);
    }
    auto a=profile.initial(f.layouts,viewer),b=profile.initial(altered,viewer);
    std::vector<Move> choices;
    legal_moves(a,choices);
    expect_value(state_hash(a)!=state_hash(b) && !choices.empty(),"isolation setup");
    expect_value(encode(observe(a,viewer),choices.front())==encode(observe(b,viewer),choices.front()),
                 "hidden layout affected row");
    a.flag_revealed[(viewer+1)%kSeats]=true;
    expect_value(encode(observe(a,viewer),choices.front())!=encode(observe(b,viewer),choices.front()),
                 "public reveal lost");
  }
}
}
