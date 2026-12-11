#define main fv_match_entry
#include "match.cpp"
#undef main
#include "../../sim/replay.h"

namespace {
void resume(const char* path,const char* prior_file,int requested) {
  std::ifstream log(path,std::ios::binary);
  expect_value(bool(log),"FV resume requires a self-play log");
  std::string line;
  expect_value(bool(std::getline(log,line)),"missing FV resume header");
  const auto header=parse_json(line);
  Rules rules;
  IdentityVisibility visibility;
  auto state=replay_initial(header,rules,&visibility);
  const auto loaded=load_opening_prior(prior_file);
  const auto prior=replay_opening_prior(header,loaded ? &*loaded : nullptr);
  expect_value(prior,"FV resume requires the recorded prior");
  DecisionHistory history(state,t1,rules);
  Rng rng(mix_seed(std::stoull(header.at("seed").str()),1));
  expect_value(bool(std::getline(log,line)),"missing FV resume opening frame");
  for (int ply=0;ply<requested;++ply) {
    expect_value(bool(std::getline(log,line)) && state.result==Result::Ongoing,"FV resume prefix is incomplete");
    const auto frame=parse_json(line);
    const auto view=observe(state,state.to_move,visibility);
    const auto move=select_move(view,rules,t1,history,*prior,rng,visibility);
    const auto& event=frame.at("event").array;
    expect_value(frame.at("seq").integer()==ply+1 && event[0].integer()==state.to_move &&
                 event[1].integer()==move.from && event[2].integer()==move.to,"FV resume prefix move drift");
    apply_move(state,history,move,rules);
  }
  expect_value(state.result==Result::Ongoing,"FV resume requires an ongoing position");
  const auto view=observe(state,state.to_move,visibility);
  auto baseline_rng=rng;
  const auto old=select_move(view,rules,t1,history,*prior,baseline_rng,visibility);
  TacticalProofTrace trace;
  const auto next=select_move(view,rules,candidate,history,*prior,rng,visibility,&trace);
  if (visibility==full)
    expect_value(!(next==old) && proven_win(trace.analysis,winner_sign(state)) && trace.analysis.proof_nodes>0,
                 "FV failed to fire at the resumed full-visibility root");
  else
    expect_value(next==old && trace.analysis.nodes==0 && rng.s==baseline_rng.s,
                 "FV fired at a resumed dual or dark root");
  std::cout<<"{\"visibility\":"<<int(visibility)<<",\"ply\":"<<state.ply
           <<",\"nodes\":"<<trace.analysis.nodes<<"}\n";
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==4,"usage: fv_resume LOG PRIOR PLY");
    resume(argv[1],argv[2],std::stoi(argv[3]));
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
