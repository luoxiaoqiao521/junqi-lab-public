#include "fixtures.h"
#include <iostream>

namespace rv2 {
struct Row {
  int positions=0, available=0, played=0;
  std::vector<std::pair<std::string,int>> examples;
  void include(const std::string& key,int ply) {
    ++positions;
    if (key!="-" && examples.size()<3 && (examples.empty() || examples.back().first!=key))
      examples.emplace_back(key,ply);
  }
};

struct Audit {
  int games=0, plies=0, legal=0, collisions=0, reveal_events=0, marshals=0;
  int draws=0, at71=0, aligned=0, early=0, continued=0, after70=0;
  int other_end=0, code1=0, incomplete=0;
  int bomb_flag=0, bomb_mine=0;
  std::array<Row,Count> rows{};
  std::vector<Move> moves;
  std::string arc_case="-", draw_case="-", reveal_case="-";

  void census(const State& before,Move chosen,const std::string& key) {
    legal_moves(before,moves);
    legal+=static_cast<int>(moves.size());
    EngineerPaths paths;
    Tags available;
    int found=0;
    for (const Move move:moves) {
      const auto tags=classify(before,move,paths);
      const bool played=move==chosen;
      if (played && tags[LongArc] && key!="-" && arc_case=="-")
        arc_case=key+"/"+std::to_string(before.ply+1);
      found+=played;
      available|=tags;
      for (int i=0;i<Count;++i) if (tags[i]) {
        ++rows[i].available;
        rows[i].played+=played;
      }
    }
    expect_value(found==1,"recorded action missing or duplicated");
    for (int i=0;i<Count;++i) if (available[i]) rows[i].include(key,before.ply+1);
  }

  void reveal(const State& before,const ArchiveReview& review,const ArchiveRows& raw,size_t row) {
    const auto move=review.last.move;
    unsigned deaths=0;
    for (int n:{move.from,move.to}) {
      if (before.rank_at[n]==Marshal && !review.state.alive[before.id_at[n]]) {
        const int seat=before.seat_at[n];
        deaths|=1u<<seat;
        ++marshals;
        expect_value(review.state.flag_revealed[seat],"missing reveal state");
      }
    }
    // ArchiveReview::play has independently checked the two source coordinates
    // against actual flags and the core's mask. Also reject duplicate coordinates.
    int slots=0;
    for (size_t i:{row+6,row+8}) slots+=raw.byte(i)!=0 || raw.byte(i+1)!=0;
    expect_value(deaths==review.last.revealed_mask && slots==static_cast<int>(std::bitset<4>(deaths).count()),
                 "marshal loss and recorded flag slots differ");
    reveal_events+=deaths!=0;
    if (before.rank_at[move.from]==Bomb && review.last.outcome==Outcome::BothRemoved) {
      bomb_flag+=before.rank_at[move.to]==Flag;
      bomb_mine+=before.rank_at[move.to]==Mine;
    }
  }

  void game(const ArchiveRows& raw,const std::string& key,const std::array<Rules,2>& profiles) {
    const auto& rules=profiles[0];
    ArchiveReview review;
    review.render_frames=false;
    init_state(review.state,raw.layouts,archive_first_seat(raw),rules);
    int last_contact=0, first_draw=0, draw_event=0, threshold_event=0;
    bool past71=false;
    for (int i=0;i<raw.entries;++i) {
      const auto row=raw.row(i);
      if (raw.byte(row)==245) {
        review.control(raw,row,i+1,rules);
        if (review.state.result==Result::Draw) draw_event=i+1;
        continue;
      }
      expect_value(raw.byte(row)==95,"unrecognized source event");
      const State before=review.state;
      past71|=before.ply-last_contact>=71;
      review.play(raw,row,i+1,rules);
      const int ply=review.state.ply;
      if ((raw.byte(row+1)&3)!=0) {
        after70+=before.ply-last_contact==70;
        last_contact=ply;
        ++collisions;
      }
      if (ply-last_contact==71 && !threshold_event) threshold_event=i+1;
      reveal(before,review,raw,row);
      if (review.last.revealed_mask && key!="-" && reveal_case=="-")
        reveal_case=key+"/"+std::to_string(ply);
      census(before,review.last.move,key);
      // Source controls own turn/retirement. Only step() adjudicates a forced draw.
      for (const auto& profile_rules:profiles) {
        State next=before;
        const auto event=step(next,review.last.move,profile_rules);
        expect_value(next.no_progress==ply-last_contact && event.outcome==review.last.outcome &&
                     event.revealed_mask==review.last.revealed_mask,"per-move core disagreement");
        if (event.end_reason==EndReason::NoProgressDraw && !first_draw) first_draw=i+1;
        expect_value((next.result==Result::Draw)==(ply-last_contact>=71),"wrong forced draw point");
      }
    }
    expect_value(review.captured_flag==kNone,"retirement missing");
    ++games;
    plies+=review.state.ply;
    continued+=past71;
    draws+=draw_event!=0;
    at71+=draw_event && review.state.ply-last_contact==71;
    const bool match=first_draw && first_draw==threshold_event && draw_event==first_draw+1;
    if (match && key!="-" && draw_case=="-") draw_case=key+"/"+std::to_string(review.state.ply);
    aligned+=match;
    // Only a later move is evidence of an early stop. Keep other terminal
    // codes at this very ply separate from the explicit draw witnesses.
    early+=first_draw && (past71 || first_draw!=threshold_event);
    if (first_draw && !past71 && !draw_event) {
      other_end+=review.ended;
      code1+=review.ended && raw.byte(raw.row(raw.entries-1)+3)==1;
      incomplete+=!review.ended;
    }
  }

  void print() const {
    std::cout<<games<<' '<<plies<<' '<<legal<<' '<<collisions<<' '<<reveal_events<<' '<<marshals<<' '
             <<draws<<' '<<at71<<' '<<aligned<<' '<<early<<' '<<continued<<' '<<after70<<' '
             <<bomb_flag<<' '<<bomb_mine<<' '<<other_end<<' '<<code1<<' '<<incomplete<<'\n';
    std::cout<<reveal_case<<' '<<draw_case<<' '<<arc_case<<'\n';
    for (const auto& row:rows) {
      std::cout<<row.positions<<' '<<row.available<<' '<<row.played;
      for (const auto& item:row.examples) std::cout<<' '<<item.first<<'/'<<item.second;
      std::cout<<'\n';
    }
  }
};
}

int main(int argc,char** argv) {
  using namespace rv2;
  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);
  try {
    if (argc==1) {
      fixtures();
      route_tests();
      std::cout<<"PASS profiles=4 clocks=4 contacts=20 viewers=4 routes=12\n";
      return 0;
    }
    if (argc!=2 || std::string(argv[1])!="--audit") return 2;
    const std::array<Rules,2> profiles={profile("ruleset-cw",true),profile("ruleset-selfplay-cw",true)};
    Audit audit;
    std::string key,hex;
    while (std::cin>>key) {
      expect_value(key=="-" || (key.size()==16 && key.find_first_not_of("0123456789abcdef")==std::string::npos),
                   "invalid anonymous key");
      expect_value(bool(std::cin>>hex),"incomplete audit input");
      audit.game(ArchiveRows(decode_archive_tape(hex)),key,profiles);
    }
    expect_value(std::cin.eof() && audit.games>0,"empty or failed intake");
    audit.print();
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<"RV2: "<<error.what()<<'\n';
    return 1;
  }
}
