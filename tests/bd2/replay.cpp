#include "features.h"
#include "projection.h"
#include "../bd1/replay.cpp"
#include "../../sim/decision.h"
#include "../../sim/dark_proof.h"
#include "../../sim/private_player.h"
#include "../../sim/v5_search.h"
#include <memory>

namespace bd2 {
struct Stream : Prefix {
  Trace trace;
  explicit Stream(const Observation& view) : Prefix(view) {}
};

struct Frame {
  State before;
  StepInfo event;
  int viewer;
  Forecast base;
  std::array<int,Heads> start,end;
};

struct Sample : Inputs {
  Scores baseline{};
  std::vector<Stream> streams;
  std::vector<Frame> frames;
  bool dark;
  IdentityVisibility mode;

  Sample(const State& s,int visibility,int only=-1) : dark(!visibility),mode(modes.at(visibility)) {
    for (int i=0;i<kSeats;++i) if (only<0 || i==only) streams.emplace_back(observe(s,i,mode));
  }

  std::array<int,Heads> offsets() const {
    return {heads[Attack].count(),heads[Piece].count(),heads[Headquarters].count()};
  }

  void label(const Frame& f) {
    const auto& s=f.before;
    const auto m=f.event.move;
    auto* a=heads[Attack].row(f.start[Attack]);
    a[0]=float(category(s.rank_at[m.from],s.rank_at[m.to],f.event.outcome));
    a[3]=float(f.event.outcome==Outcome::DefenderWins);
    for (int i=f.start[Piece];i<f.end[Piece];++i) {
      auto* r=heads[Piece].row(i);
      r[0]=float(s.rank_at[int(r[4])]);
    }
    for (int i=f.start[Headquarters];i<f.end[Headquarters];++i) {
      auto* r=heads[Headquarters].row(i);
      const int seat=int(r[4]),left=hq(seat,0);
      r[0]=float(s.seat_at[left]==seat && s.rank_at[left]==Flag);
      r[3]=float((f.event.revealed_mask&(1u<<seat))!=0);
    }
  }

  template<class Play> void play(State& s,Move m,const Rules& profile,const Parameters& params,Play apply) {
    const bool contact=streams.front().view.seat_at(m.to)!=kNone;
    const State before=s;
    std::array<Forecasts,kSeats> plans;
    const size_t first=frames.size();
    if (contact) for (const auto& stream:streams) {
      const auto& v=stream.view;
      auto& plan=plans[v.viewer];
      plan=predict(v,stream.marks,stream.history,m,profile,params);
      const auto begin=offsets();
      emit(v,stream.marks,stream.trace,m,dark,params.library,plan[BL]);
      frames.push_back({before,{},v.viewer,plan[BL],begin,offsets()});
    }
    const StepInfo event=apply();
    expect_value(m==event.move && contact==(event.outcome!=Outcome::Move),"event drift");
    const int phase=before.ply<=30 ? 0 : before.ply<=80 ? 1 : 2;
    for (size_t i=first;i<frames.size();++i) {
      auto& f=frames[i];
      f.event=event;
      label(f);
      for (int arm=0;arm<Arms;++arm)
        score(baseline[phase][arm],plans[f.viewer][arm],before,event,f.viewer,dark);
    }
    for (auto& stream:streams) {
      stream.trace.advance(stream.view,stream.marks,m,event.outcome);
      stream.advance(observe(s,stream.view.viewer,mode),event,profile);
    }
  }
};

std::unique_ptr<Sample> replay(const ArchiveRows& raw,int mode,const Parameters& params) {
  ArchiveReview review;
  begin_review(review,raw);
  auto out=std::make_unique<Sample>(review.state,mode);
  for (int i=0;i<raw.entries;++i) {
    const auto row=raw.row(i);
    if (raw.byte(row)==245) {
      review.control(raw,row,i+1,rules);
      for (auto& stream:out->streams) {
        stream.view=observe(review.state,stream.view.viewer,out->mode);
        stream.history.retain(stream.view);
      }
    } else {
      const int from=raw.point(row+2),to=raw.point(row+4);
      expect_value(raw.byte(row)==95 && from>=0 && to>=0,"bad event");
      out->play(review.state,{uint8_t(from),uint8_t(to)},rules,params,[&]{
        review.play(raw,row,i+1,rules);
        return review.last;
      });
    }
  }
  expect_value(review.ended && review.captured_flag==kNone,"incomplete record");
  return out;
}

std::unique_ptr<Sample> engine(uint64_t seed,const char* rule_text,const char* library,
                               const char* config,const Parameters& params) {
  Rules profile;
  std::string error;
  expect_value(parse_rules(rule_text,profile,error) && profile.marshal_reveals_flag &&
               !profile.ccw && profile.no_progress_limit==71,"transfer profile");
  const auto limits=dark_proof::load_limits(config);
  expect_value(limits.time.count()==0,"wall-clock proof");
  const auto deal=v5::deal(library,seed,profile);
  State s;
  init_state(s,deal.ranks,deal.first,profile);
  auto out=std::make_unique<Sample>(s,0);
  auto mode=simulation_policy("v3-native-proof");
  mode.live_belief=true;
  DecisionHistory history(s,mode,profile);
  PrivatePlayers players(true,profile,true);
  while (s.result==Result::Ongoing) {
    const auto v=observe(s,s.to_move,IdentityVisibility::OwnAndPublic);
    Move m;
    expect_value(players.choose(v,m),"missing v3 move");
    m=dark_proof::pick(v,history,profile,limits).move.value_or(m);
    expect_value(is_legal(s,m),"bad practice move");
    const State before=s;
    out->play(s,m,profile,params,[&]{
      const auto e=step(s,m,profile);
      players.observe({s.ply,e.seat,e.move,e.outcome,e.revealed_mask,e.eliminated_mask,e.skipped_mask});
      history.advance(before,s,e,profile);
      return e;
    });
  }
  return out;
}

std::unique_ptr<Sample> fixture(int test,int mode,bool changed,const Parameters& params) {
  const int viewer=test%kSeats;
  Rng rng(20261213+test);
  for (int trial=0;trial<20;++trial) {
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    for (auto& layout:layouts) generate_layout(layout,rng);
    State s;
    init_state(s,layouts,(viewer+1)%kSeats,rules);
    std::vector<Move> moves;
    legal_moves(s,moves);
    for (auto quiet:moves) {
      if (s.seat_at[quiet.to]!=kNone) continue;
      auto next=s;
      step(next,quiet,rules);
      std::vector<Move> candidates;
      legal_moves(next,candidates);
      for (auto attack:candidates) {
        if (attack.to==quiet.to || next.seat_at[attack.to]<0 ||
            !isolation_pair(s,quiet,attack,viewer,modes[mode],rules,params)) continue;
        if (changed) {
          const int owner=s.seat_at[attack.to];
          for (int slot=0;slot<kPiecesPerSeat;++slot) {
            const int n=layout_slot_node(owner,slot);
            if (n==quiet.from || n==attack.to || s.rank_at[n]<Engineer) continue;
            if (resolve(s.rank_at[attack.from],s.rank_at[n],rules)!=
                resolve(s.rank_at[attack.from],s.rank_at[attack.to],rules)) {
              swap_nodes(s,attack.to,n);
              break;
            }
          }
          if (!mode) {
            const int ally=(viewer+2)%kSeats,a=layout_slot_node(ally,0);
            for (int j=1;j<5;++j) if (s.rank_at[a]!=s.rank_at[layout_slot_node(ally,j)]) {
              swap_nodes(s,a,layout_slot_node(ally,j));
              break;
            }
          }
        }
        auto out=std::make_unique<Sample>(s,mode,viewer);
        for (Move m:{quiet,attack}) out->play(s,m,rules,params,[&]{return step(s,m,rules);});
        return out;
      }
    }
  }
  throw std::runtime_error("no pair");
}

BD_API Sample* bd2_rows(const char* tape,int size,int mode,const int* human,const int* library,
                        const double* weights,int seed,const char* rule_text,const char* path,
                        const char* proof,int* shape,float** data) noexcept {
  try {
    const auto h=read_prior(human),l=read_prior(library);
    const auto models=read_models(weights);
    const Parameters params{h,l,models};
    auto out=size ? replay(ArchiveRows(std::string(tape,size)),mode,params) :
      path ? engine(seed,rule_text,path,proof,params) : fixture(seed/2,mode,seed%2!=0,params);
    for (auto& rows:out->heads) {
      *shape++=rows.count();
      *shape++=rows.width;
      *data++=rows.data.data();
    }
    return out.release();
  } catch (...) { return nullptr; }
}

BD_API void bd2_free(Sample* out) noexcept { delete out; }

BD_API int bd2_project(Sample* out,double* pieces,const double* flags,int draws,double* stats) noexcept {
  try {
    project(*out,pieces,flags,draws,stats);
    return 1;
  } catch (...) { return 0; }
}

using Learned=std::array<std::array<Cell,Tasks>,phases>;
BD_API int bd2_score(Sample* out,const double* attack,const double* pieces,const double* flags,
                     double* result) noexcept {
  try {
    Learned learned{};
    for (const auto& f:out->frames) {
      auto p=f.base;
      std::copy_n(attack+Classes*f.start[Attack],Classes,p.outcome.begin());
      const double mine=f.base.outcome[MineHit];
      p.lose=p.outcome[Lost]+(mine>0 ? p.outcome[MineHit]*
        std::clamp((f.base.lose-f.base.outcome[Lost])/mine,0.,1.) : 0.);
      for (int i=f.start[Piece];i<f.end[Piece];++i) {
        const int role=int(out->heads[Piece].row(i)[3]);
        if (role) std::copy_n(pieces+RankCount*i,RankCount,(role==1?p.attacker:p.defender).begin());
      }
      for (int i=f.start[Headquarters];i<f.end[Headquarters];++i)
        p.headquarters[int(out->heads[Headquarters].row(i)[4])]=flags[2*i+1];
      const int phase=f.before.ply<=30 ? 0 : f.before.ply<=80 ? 1 : 2;
      score(learned[phase],p,f.before,f.event,f.viewer,out->dark);
    }
    for (int phase=0;phase<phases;++phase) {
      for (auto& arm:out->baseline[phase]) for (auto& cell:arm)
        result=std::copy(cell.begin(),cell.end(),result);
      for (auto& cell:learned[phase]) result=std::copy(cell.begin(),cell.end(),result);
    }
    return 1;
  } catch (...) { return 0; }
}
}
