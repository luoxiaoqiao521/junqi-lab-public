#include "table.h"
#include "../d1/metrics.h"
#include "../../sim/archive_review.h"

namespace do2 {
// Referee-only hindsight. For every completed action, look for the first
// response of its partner at +1 or +2 actual plies (controls are not moves).
struct Counts {
  int games=0,plies=0,partners=0,one=0,attack=0,defend=0,either=0,recapture=0;
  void merge(const Counts& b) {
    games+=b.games; plies+=b.plies; partners+=b.partners; one+=b.one;
    attack+=b.attack; defend+=b.defend; either+=b.either; recapture+=b.recapture;
  }
  void print() const {
    std::cout<<",\"games\":"<<games<<",\"plies\":"<<plies<<",\"partners\":"<<partners
             <<",\"one\":"<<one<<",\"attack\":"<<attack<<",\"defend\":"<<defend
             <<",\"either\":"<<either<<",\"recapture\":"<<recapture;
  }
};

struct Window {
  Counts total;
  int last[kSeats]={-3,-3,-3,-3}, previous=kNone;
  void record(const State& before,const StepInfo& e,const State& after,const Rules& rules) {
    const int actor=e.seat,partner=actor^2,side=team_of(actor);
    const auto m=e.move;
    const bool takes=e.outcome==Outcome::AttackerWins || e.outcome==Outcome::BothRemoved;
    const int gap=after.ply-last[partner];
    if (gap<=2) {
      ++total.partners;
      total.one+=gap==1;
      // A successful capture realizes an outgoing threat. A rescue leaves
      // the threatened target alive and removes an incoming capture edge.
      const auto old=d1::threats(before,side^1,rules),now=d1::threats(after,side^1,rules);
      bool saves=false;
      for (int i=0;i<kPieces && !saves;++i) {
        const auto removed=old[i]&~now[i];
        if (removed.any()) for (int j=0;j<kPieces;++j) if (removed[j] && after.alive[j]) saves=true;
      }
      total.attack+=takes;
      total.defend+=saves;
      total.either+=takes || saves;
      total.recapture+=gap==2 && m.to==previous && e.outcome!=Outcome::Move && (takes || saves);
    }
    last[partner]=-3;
    last[actor]=after.ply;
    previous=e.outcome!=Outcome::Move && after.seat_at[m.to]>=0 ? int(m.to) : kNone;
    ++total.plies;
  }
};

Counts replay(const std::string& hex,const Rules& rules) {
  const ArchiveRows raw(decode_archive_tape(hex));
  ArchiveReview review;
  review.render_frames=false;
  init_state(review.state,raw.layouts,archive_first_seat(raw),rules);
  Window window;
  for (int i=0;i<raw.entries;++i) {
    const auto row=raw.row(i);
    if (raw.byte(row)==245) review.control(raw,row,i+1,rules);
    else {
      expect_value(raw.byte(row)==95,"unsupported event");
      const State before=review.state;
      review.play(raw,row,i+1,rules);
      window.record(before,review.last,review.state,rules);
    }
  }
  expect_value(review.ended && review.captured_flag==kNone && window.total.plies>0,"incomplete");
  window.total.games=1;
  return window.total;
}

void archive(const Json& j) {
  Rules rules;
  std::string error;
  expect_value(parse_rules(archive_review_rules(read_text(j.at("archive_file").str().c_str()),false),
                          rules,error),"archive rules");
  Counts all;
  int groups=0;
  // One trajectory per line, with sanitized variants. Nothing per game is emitted.
  for (std::string line;std::getline(std::cin,line);) {
    std::istringstream variants(line);
    Counts best;
    for (std::string hex;variants>>hex;) {
      try {
        const auto game=replay(hex,rules);
        if (game.plies>best.plies) best=game;
      } catch (const std::runtime_error&) { continue; }
    }
    ++groups;
    all.merge(best);
  }
  expect_value(all.games>0,"no complete archive games");
  std::cout<<"{\"groups\":"<<groups<<",\"rules\":\""<<rules_hash(rules)<<"\"";
  all.print();
  std::cout<<"}"<<std::endl;
}

void engine(const Json& j,int begin,int end) {
  const Config cfg(j);
  const int first=j.at("trigger_seed").integer();
  expect_value(begin>=0 && end>begin && end<=j.at("trigger_games").integer(),"trigger range");
  for (int i=begin;i<end;++i) {
    Table table(v5::deal(cfg.value.library,first+i,cfg.rules),cfg);
    Window window;
    while (table.state.result==Result::Ongoing) {
      const State before=table.state;
      const auto e=table.play(table.practice());
      window.record(before,e,table.state,cfg.rules);
    }
    window.total.games=1;
    std::cout<<"{\"seq\":"<<i<<",\"seed\":"<<first+i<<",\"result\":"<<int(table.state.result)
             <<",\"proof_calls\":"<<table.calls<<",\"proof_moves\":"<<table.wins<<",\"gate\":";
    table.gate.print();
    window.total.print();
    std::cout<<"}"<<std::endl;
  }
}
}

int main(int argc,char** argv) {
  try {
    const auto j=do2::plan();
    if (argc==2 && std::string(argv[1])=="archive") do2::archive(j);
    else if (argc==4 && std::string(argv[1])=="engine")
      do2::engine(j,std::stoi(argv[2]),std::stoi(argv[3]));
    else return 2;
  } catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
