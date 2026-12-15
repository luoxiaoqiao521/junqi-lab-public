#include "screen.cpp"
#include "ledger.h"
#include "../bd1/replay.cpp"

namespace bl10 {
const std::pair<int,v5::Deal> deal_for(int arm,int i,const Experiment& x) {
  if (arm==0) return {x.original.at("pilot_seed").integer()+i,x.panel.pilot.at(i)};
  static const screen::Fresh l(x.panel,x.cfg,73140001,200),bl(x.panel,x.cfg,73160001,150);
  return (arm==1?l:bl).deals.at(i);
}

void engine(std::ostream& out,int arm,int i,int team,int stride,int seq) {
  const auto& x=experiment();
  const auto [seed,deal]=deal_for(arm,i,x);
  screen::Match t(deal,x.cfg,x.base);
  const auto& s=t.state;
  Ledger ledger(s,x.base,x.plan,stride,seq);
  EndReason end=EndReason::None;
  int first=kNone;
  while (s.result==Result::Ongoing) {
    const int side=int(team_of(s.to_move)!=team);
    const bool d1=side==0 || arm==2;
    const auto m=!d1 ? t.gate() : arm==0 ? t.candidate(false) : t.pick(side,arm==1 || side==1);
    ledger.score(s,t.streams,t.prefixes,x.base,x.cfg,m,d1);
    const auto e=t.apply(m);
    end=e.end_reason;
    for (int k=0;k<kSeats;++k) if (first<0 && e.exit_reason[k]==ExitReason::FlagRemoved)
      first=int(team_of(k)!=team);
  }
  out<<"{\"seed\":"<<seed<<",\"first\":"<<deal.first<<",\"result\":"<<int(s.result)
     <<",\"end_reason\":"<<int(end)<<",\"plies\":"<<s.ply<<",\"first_flag_lost_by\":"<<first
     <<",\"nodes\":"<<t.stats.nodes<<",\"nodes_opp\":"<<t.nodes_opp
     <<",\"logged\":["<<t.queries[0]<<','<<t.queries[1]<<"]";
  ledger.print(out);
}

// Archive controls are consumed by the native archive adapter, never by a
// policy. Use the BD2 prefix update because flag retirement is a later record.
void human(std::ostream& out,const char* tape,int size,const int* prior,int stride,int seq) {
  const auto& x=experiment();
  const auto cfg=x.cfg;
  const BeliefPackage base{bd1::read_prior(prior)};
  ArchiveRows raw(std::string(tape,static_cast<size_t>(size)));
  ArchiveReview review;
  bd1::begin_review(review,raw);
  const auto& s=review.state;
  std::vector<History> streams;
  std::vector<bd3::History> prefixes;
  for (int v=0;v<kSeats;++v) {
    streams.emplace_back(observe(s,v,dual));
    prefixes.emplace_back(streams.back().view);
  }
  Ledger ledger(s,base,x.plan,stride,seq);
  auto d1=streams;
  std::array<int,8> missing{};
  for (int i=0;i<raw.entries;++i) {
    const auto row=raw.row(i);
    if (raw.byte(row)==245) {
      review.control(raw,row,i+1,bd1::rules);
      for (auto& h:streams) h.view=observe(s,h.view.viewer,dual);
      continue;
    }
    const int from=raw.point(row+2),to=raw.point(row+4);
    expect_value(raw.byte(row)==95 && from>=0 && to>=0,"record move");
    const Move m{uint8_t(from),uint8_t(to)};
    // D1 uses public flag survival when the victim remains active. In the
    // archive, retirements and skips follow the move as separate events.
    // Wait until all of them are observed. Keep BD3's raw B1 history intact.
    for (auto& h:d1) {
      const auto next=observe(s,h.view.viewer,dual);
      if (!s.ply) h.view=next;
      else h.advance(next,review.last.move,review.last.outcome,cfg.rules);
    }
    ledger.score(s,streams,prefixes,base,cfg,m,true,&d1[s.to_move],&missing);
    review.play(raw,row,i+1,bd1::rules);
    for (auto& h:streams) {
      const auto next=observe(s,h.view.viewer,dual);
      auto& prefix=prefixes[h.view.viewer];
      prefix.advance(h.view,next,m,review.last.outcome,bd1::rules);
      advance_contact_ranks(h.shared,public_view(h.view),public_view(next),m,review.last.outcome,bd1::rules);
      h.view=next; h.personal=prefix.marks;
    }
  }
  expect_value(review.ended && review.captured_flag==kNone,"incomplete archive");
  out<<"{\"plies\":"<<s.ply<<",\"missing\":";
  array_json(out,missing.data(),8);
  ledger.print(out);
}

BD_API const char* bl_replay(int arm,int i,int team,int stride,int seq,
                             const char* tape,int size,const int* prior) noexcept {
  thread_local std::string result;
  try {
    std::ostringstream out;
    out<<std::setprecision(16);
    if (arm<0) human(out,tape,size,prior,stride,seq);
    else engine(out,arm,i,team,stride,seq);
    result=out.str();
    return result.c_str();
  } catch (const std::exception& e) {
    if (arm>=0) std::cerr<<e.what()<<std::endl;
    return nullptr;
  } catch (...) { return nullptr; }
}
}
