#include "../../core/layout.h"
#include "../../core/rng.h"
#include "../../sim/tactical_search.h"
#include "../../sim/visible_terminal.h"
#ifdef FP_FROZEN_STOCK
#include "../../build/fp/stock.h"
#endif
#include "../eg/fixtures.h"
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

namespace {
using namespace jq;
using Clock=std::chrono::steady_clock;

tactical::Speedups options(int mask) {
  return {bool(mask&1),bool(mask&2),bool(mask&4),bool(mask&8)};
}

int64_t cpu() {
  FILETIME started,ended,kernel,user;
  expect_value(GetThreadTimes(GetCurrentThread(),&started,&ended,&kernel,&user)!=0,"FP CPU clock");
  const auto ticks=[](FILETIME value) {return (uint64_t(value.dwHighDateTime)<<32)|value.dwLowDateTime;};
  return static_cast<int64_t>(100*(ticks(kernel)+ticks(user)));
}

bool same_proof(const tactical::Analysis& a,const tactical::Analysis& b) {
  return a.value==b.value && a.terminal_distance==b.terminal_distance;
}

void controls(const Rules& rules) {
  const auto root=eg_test::three_ply_win();
  const auto stock=tactical::analyze(root,rules,{3,250000});
  expect_value(stock.value==1 && stock.terminal_distance==3,"FP proof fixture");
  for (int mask=1;mask<16;++mask) {
    tactical::detail::Search cache(rules,{3,250000},options(mask));
    const auto cold=cache.run(root);
    const auto warm=cache.run(root);
    const auto shallow=tactical::analyze(root,rules,{2,250000},options(mask));
    expect_value(same_proof(stock,cold) && same_proof(cold,warm) && tactical::recheck(root,rules,cold) &&
                 tactical::recheck(root,rules,warm) && shallow.value==0,"FP cache or depth changed proof");
    auto false_claim=cold;
    false_claim.move=Move{0,0};
    expect_value(!tactical::recheck(root,rules,false_claim),"FP accepted illegal witness");
    auto boundary=rules;
    boundary.truncation_cap=root.ply+2;
    expect_value(tactical::analyze(root,boundary,{3,250000},options(mask)).value==0,"FP missed cap");
    boundary=rules;
    boundary.no_progress_limit=1;
    boundary.draw_before_win=true;
    expect_value(same_proof(tactical::analyze(root,boundary,{3,250000}),
                           tactical::analyze(root,boundary,{3,250000},options(mask))),"FP missed quiet draw");
  }
}

void frozen(const State& root,const Rules& rules,tactical::Limits limits,const tactical::Analysis& old) {
  const auto got=tactical::analyze(root,rules,limits);
  expect_value(got.value==old.value && got.depth==old.depth && got.move==old.move &&
               got.terminal_distance==old.terminal_distance && got.nodes==old.nodes &&
               got.table_hits==old.table_hits && got.proof_nodes==old.proof_nodes &&
               got.replies_checked==old.replies_checked && got.table_peak_bytes==old.table_peak_bytes &&
               got.budget_exhausted==old.budget_exhausted,"FP changed frozen default");
}

tactical::Analysis analyze(const State& root,const Rules& rules,tactical::Limits limits,int mask) {
  if (mask) return tactical::analyze(root,rules,limits,options(mask));
#ifdef FP_FROZEN_STOCK
  const auto old=fp_stock::analyze(root,rules,{limits.depth,limits.nodes});
  return {old.value,old.depth,old.move,old.terminal_distance,old.nodes,old.table_hits,old.proof_nodes,
          old.replies_checked,old.table_peak_bytes,old.budget_exhausted};
#else
  throw std::logic_error("FP benchmark requires the frozen reference built by run.py");
#endif
}

void measure(const State& board,const Rules& rules,Move old,int mask,tactical::Limits limits,
             uint64_t seed,int reveal,bool reference) {
  const auto root=visible_terminal_board(observe(board,board.to_move,IdentityVisibility::AllIdentities));
  expect_value(root.has_value(),"FP full observation did not reconstruct");
  const auto start_cpu=cpu();
  const auto start=Clock::now();
  const auto value=analyze(*root,rules,limits,mask);
  const auto elapsed=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();
  const bool verified=value.value && tactical::recheck(*root,rules,value);
  const auto spent=cpu()-start_cpu;
  if (reference) frozen(*root,rules,limits,value);
  const bool change=verified && value.value==(team_of(root->to_move,root->match)==0 ? 1 : -1) &&
                    value.move && !(old==*value.move);
  std::cout<<'['<<seed<<','<<board.ply<<','<<reveal<<','<<value.value<<','<<value.depth<<','
           <<value.terminal_distance.value_or(-1)<<','<<value.budget_exhausted<<','<<verified<<','
           <<change<<','<<elapsed<<','<<spent<<','<<value.nodes<<','<<value.table_peak_bytes<<','
           <<int(old.from)<<','<<int(old.to)<<','<<(value.move ? int(value.move->from) : -1)<<','
           <<(value.move ? int(value.move->to) : -1)<<"]\n";
  expect_value(!value.value || verified,"FP independent replay disagreement");
}

void panel(const Rules (&rules)[2],int mask,tactical::Limits limits,bool reference) {
  uint64_t seed,layout;
  int reveal, first, plies, result;
  while (std::cin>>seed>>reveal>>first>>layout>>plies>>result) {
    State board;
    Rng opening(seed);
    int8_t layouts[kSeats][kPiecesPerSeat]{};
    uint64_t hash=0;
    for (auto& ranks:layouts) {
      generate_layout(ranks,opening);
      for (int rank:ranks) hash=mix_seed(hash,rank+1);
    }
    const auto& rule=rules[reveal];
    const auto start=rule.random_first_seat ? int(opening.below(kSeats)) : 0;
    expect_value(hash==layout && start==first,"FP EG layout or first seat differs");
    init_state(board,layouts,first,rule);
    for (int ply=0;ply<plies;++ply) {
      int selected, actor, from, to, count;
      expect_value(bool(std::cin>>selected>>actor>>from>>to>>count),"FP truncated root list");
      const Move move{static_cast<uint8_t>(from),static_cast<uint8_t>(to)};
      const auto view=observe(board,board.to_move,IdentityVisibility::AllIdentities);
      expect_value(board.ply==ply && actor==board.to_move && count==endgame_play::live_count(view) &&
                   is_legal(board,move),"FP EG root replay mismatch");
      if (selected) {
        try {
          measure(board,rule,move,mask,limits,seed,reveal,reference);
        } catch (const std::exception&) {
          std::cerr<<"FP failing root "<<seed<<':'<<ply<<" profile="<<reveal<<'\n';
          throw;
        }
      }
      step(board,move,rule);
    }
    expect_value(int(board.result)==result,"FP EG end replay mismatch");
  }
  expect_value(std::cin.eof(),"FP invalid panel");
}
}

int main(int argc,char** argv) {
  try {
    expect_value(argc==3 || argc==7,"FP requires rules pair and optional arm/depth/nodes/frozen");
    Rules rules[2];
    std::string error;
    for (int i=0;i<2;++i)
      expect_value(parse_rules(read_text(argv[1+i]),rules[i],error) && !rules[i].ccw,"FP clockwise rules");
    if (argc==3) {
      for (const auto& profile:rules) controls(profile);
      std::cout<<"PASS FP cold/warm, shallow/forced proof, illegal witness, cap and quiet draw\n";
    } else {
      panel(rules,std::stoi(argv[3]),{std::stoi(argv[4]),std::stoull(argv[5])},std::stoi(argv[6])!=0);
    }
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
