#pragma once
#include "compare.h"
#include <chrono>
#include <iostream>

namespace w1 {
using namespace jq;
using Clock=std::chrono::steady_clock;
std::vector<double> before, after, paired;
int roots=0, opportunities=0, missed_before=0, missed_after=0, changes=0, unproven_changes=0;

struct JudgmentScorer : DecisionScorer {
  bool choose(Rng& rng,Move& selected) const {
    auto old_rng=rng;
    Move old;
    const auto start=Clock::now();
    const bool old_ok=baseline_choose(*this,old_rng,old);
    const auto middle=Clock::now();
    const bool new_ok=DecisionScorer::choose(rng,selected);
    const auto finish=Clock::now();
    expect_value(old_ok && new_ok,"W1 benchmark requires two legal choices");
    const double old_ms=std::chrono::duration<double,std::milli>(middle-start).count();
    const double new_ms=std::chrono::duration<double,std::milli>(finish-middle).count();
    before.push_back(old_ms);
    after.push_back(new_ms);
    paired.push_back(new_ms-old_ms);
    ++roots;
    const bool changed=!(old==selected);
    changes+=changed;
    const auto proof=immediate_win::proof_board(view,evidence);
    const bool new_win=proof && proof->proves(selected,rules);
    unproven_changes+=changed && !new_win;
    const auto any_win=provable_team_win(view,rules,evidence);
    if (any_win) {
      ++opportunities;
      missed_before+=!proof->proves(old,rules);
      missed_after+=!new_win;
    }
    return true;
  }
};

JudgmentScorer judgment_scorer(const Observation& view,const Rules& rules,SimulationPolicy policy,
                               const DecisionHistory* history,const OpeningPrior* prior) {
  return {jq::game_scorer(view,rules,policy,history,prior)};
}

double p99(std::vector<double>& values) {
  std::sort(values.begin(),values.end());
  return values.at((99*values.size()+99)/100-1);
}

struct DiscardOutput : std::streambuf {
  int_type overflow(int_type value) override { return traits_type::not_eof(value); }
};
}

// Use J1's sealed replay and public-history updates with paired decisions.
#define game_scorer w1::judgment_scorer
#define main w1_replay_main
#include "../j1_judgment.cpp"
#undef main
#undef game_scorer

namespace w1 {
inline int judgment_main(int argc,char** argv) {
  std::ios::sync_with_stdio(false);
  DiscardOutput muted;
  const auto output=std::cout.rdbuf(&muted);
  const int status=w1_replay_main(argc,argv);
  std::cout.rdbuf(output);
  if (status || !roots) return status ? status : 2;
  std::cout << "{\"roots\":" << roots << ",\"opportunities\":" << opportunities
            << ",\"missed_before\":" << missed_before << ",\"missed_after\":" << missed_after
            << ",\"changes\":" << changes << ",\"unproven_changes\":" << unproven_changes
            << ",\"before_p99_ms\":" << p99(before) << ",\"after_p99_ms\":" << p99(after)
            << ",\"paired_p99_ms\":" << p99(paired) << "}\n";
  return 0;
}
}
