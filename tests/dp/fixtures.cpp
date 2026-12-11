#define main hb_fixture_entry
#include "../inv/hb_fusion.cpp"
#undef main
#include "../../sim/dark_proof.h"

namespace {
constexpr dark_proof::Limits dp_limits{5,25000,std::chrono::milliseconds(0)};

OpeningMarks exact_marks(const State& state) {
  OpeningMarks marks(observe(state,kNone),false);
  for (int node=0;node<kNodes;++node)
    if (state.seat_at[node]>=0) marks.ranks[node]=1u<<state.rank_at[node];
  return marks;
}

dark_proof::Proof dp(const State& state,const OpeningMarks& marks,const Rules& rules) {
  const auto view=observe(state,state.to_move);
  return dark_proof::prove(view,marks,rules,dp_limits);
}

bool fixed_dp(const State& state,const OpeningMarks& marks,const Rules& rules,Move candidate) {
  const auto pos=dark_proof::position(observe(state,state.to_move),marks);
  const auto view=dark_proof::representative(pos,false);
  const auto low=visible_terminal_board(view), high=visible_terminal_board(dark_proof::representative(pos,true));
  expect_value(low && high,"DP trap position could not be reconstructed");
  const auto actions=dark_proof::actions(pos,view,true,dp_limits.depth);
  const auto choice=std::find_if(actions.begin(),actions.end(),[&](auto move){return move.move==candidate;});
  expect_value(choice!=actions.end(),"DP trap candidate was absent");
  dark_proof::Work work{dp_limits,{}};
  const auto children=dark_proof::branches(pos,rules,*choice,*low,*high,work);
  dark_proof::Certificate decisions;
  dark_proof::Search search(rules,state.to_move,work,decisions);
  return !children.empty() && std::all_of(children.begin(),children.end(),[&](const auto& child) {
    return child.result==Result::Team0Wins || (child.result==Result::Ongoing &&
                                              search.solve(child.pos,dp_limits.depth-1,false));
  });
}

void hb_proof(bool partner,Rules rules) {
  rules.no_progress_limit=3;
  rules.ccw=true;
  rules.marshal_reveals_flag=true;
  rules.reset_on_capture_only=true;
  const auto trap=make_trap(partner,false), bright=make_trap(partner,true);
  for (const auto& state:trap.roots) {
    const auto marks=support(trap);
    expect_value(!fixed_dp(state,marks,rules,trap.risky),"DP certified the risky HB trap move");
    const auto candidate=dp(state,marks,rules);
    if (candidate.move) {
      // HB compares two specified moves. Its partner root also offers a direct flag capture.
      expect_value(partner && advance(state,*candidate.move,rules).result==Result::Team0Wins,
                   "DP selected an unexpected HB hidden certificate");
    }
  }
  const auto revealed=after_risky(bright,rules,partner);
  for (const auto& state:revealed) {
    auto evidence=exact_marks(state);
    evidence.ranks[bright.left]=evidence.ranks[bright.right]=(1u<<Flag)|(1u<<Mine);
    if (!partner) {
      expect_value(dp(state,evidence,rules).move.has_value(),"DP missed the revealed flag positive control");
      continue;
    }
    const auto view=observe(state,state.to_move);
    const Move protect{point(0,4,2),point(0,4,view.rank_at(bright.left)==Flag?1:3)};
    const auto protected_state=advance(state,protect,rules);
    std::vector<Move> replies;
    legal_moves(protected_state,replies);
    expect_value(!replies.empty(),"DP protection control did not exercise the next enemy seat");
    for (const auto reply:replies) {
      const auto after=advance(protected_state,reply,rules);
      if (after.result==Result::Team0Wins) continue;
      auto controls=exact_marks(after);
      controls.ranks[bright.left]=controls.ranks[bright.right]=(1u<<Flag)|(1u<<Mine);
      expect_value(after.to_move==0 && dp(after,controls,rules).move.has_value(),
                   "DP missed the positive control after partner protection");
    }
  }
  std::cout<<"PASS DP "<<(partner ? "partner-telepathy" : "strategy-fusion")<<" and positive controls\n";
}

void latent_move(bool rail,Rules rules) {
  rules.no_progress_limit=3;
  rules.marshal_reveals_flag=false;
  auto state=c5::two_flags();
  const int hidden=rail ? point(1,0,0) : point(1,4,2);
  const int original=rail ? Platoon : Mine, alternate=rail ? Engineer : Regiment;
  c5::put(state,0,1,point(1,3,1),Bomb);
  c5::put(state,1,1,hidden,original);
  state.flag_revealed[1]=true;
  auto marks=exact_marks(state);
  const auto control=dp(state,marks,rules);
  expect_value(control.move && control.depth>=2,"DP requires a positive multi-ply control");
  auto hidden_world=state;
  dark_proof::assign(hidden_world,hidden,alternate);
  const auto positive_next=advance(state,*control.move,rules), negative_next=advance(hidden_world,*control.move,rules);
  if (rail) {
    const Move intercept{static_cast<uint8_t>(hidden),control.move->to};
    expect_value(!is_legal(positive_next,intercept) && is_legal(negative_next,intercept),
                 "DP rail fixture did not exercise an engineer-only reply");
  } else {
    expect_value(positive_next.to_move!=negative_next.to_move,"DP mobility fixture did not exercise a skipped turn");
  }
  marks.ranks[hidden]|=1u<<alternate;
  expect_value(!dp(state,marks,rules).move,"DP certified a multi-ply hidden reply trap");
  const auto root=dark_proof::position(observe(state,state.to_move),exact_marks(state));
  auto warm=control.certificate;
  dark_proof::Work work{dp_limits,{}};
  dark_proof::Search search(rules,state.to_move,work,warm);
  expect_value(search.solve(root,control.depth,false) && search.solve(root,control.depth,true) &&
               warm.our_moves.at({root,control.depth})==*control.move,"DP warm certificate differs from cold proof");
  std::cout<<"PASS DP "<<(rail ? "hidden engineer" : "ambiguous mobility")<<" and cold/warm control\n";
}
}

int main(int argc,char** argv) {
  try {
    Rules rules;
    std::string error;
    expect_value(argc==2 && parse_rules(read_text(argv[1]),rules,error) && rules.eliminate_exhausted_movers,
                 "DP fixtures require selfplay rules");
    hb_proof(false,rules);
    hb_proof(true,rules);
    latent_move(true,rules);
    latent_move(false,rules);
    return 0;
  } catch (const dark_proof::Exhausted&) {
    std::cerr<<"DP structural test exceeded its fixed node budget\n";
    return 1;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
