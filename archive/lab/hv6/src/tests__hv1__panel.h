#pragma once
#include "../do2/search.h"
#include <set>
#include <fstream>
#include <iomanip>

namespace hv {
using namespace jq;
using do1::History;
using do1::Position;
using do1::Row;
using do1::BeliefPackage;
using do2::Config;
using do2::Clock;
using Layout=std::array<int8_t,kPiecesPerSeat>;
inline Json plan() { return parse_json(read_text("tests/hv1/plan.json")); }
inline auto mode(bool dark) { return dark ? do2::dark : do1::dual; }
inline double ms(Clock::time_point start) {
  return std::chrono::duration<double,std::milli>(Clock::now()-start).count();
}

// The same C3 key as do1::family. Only the referee handles deployments.
inline Layout family(const Layout& row) {
  Layout mirror{};
  const auto& board=Board::get();
  for (int i=0;i<kPiecesPerSeat;++i) {
    const auto& n=board.node(layout_slot_node(0,i));
    const int other=board.seat_node(0,n.r,4-n.c);
    for (int j=0;j<kPiecesPerSeat;++j)
      if (layout_slot_node(0,j)==other) mirror[i]=row[j];
  }
  return std::min(row,mirror);
}

struct Panel {
  Json params=plan();
  Config cfg{do2::plan()};
  std::vector<Layout> rows,keys;
  std::vector<int> pools[3];  // 0 train, 1 development, 2 sealed test.
  OpeningPrior::Counts counts[2]{};
  uint64_t obs[2]{};
  int training[2]{},families[3]{};
  uint64_t seed;

  // Reuse V5's uniform draw without re-reading and reparsing the same
  // validated library for every seed. Check against the native dealer.
  v5::Deal draw(const std::vector<int>& pool,uint64_t id) const {
    Rng rng(id);
    v5::Deal d;
    for (int s=0;s<kSeats;++s) {
      auto end=d.indices.begin()+s;
      int idx;
      do { idx=pool[rng.below(uint32_t(pool.size()))]; }
      while (std::find(d.indices.begin(),end,idx)!=end);
      d.indices[s]=idx;
      std::copy(rows[idx].begin(),rows[idx].end(),d.ranks[s]);
    }
    d.first=cfg.rules.random_first_seat ? int(rng.below(kSeats)) : 0;
    return d;
  }
  v5::Deal deal(int split,int index) const {
    expect_value(split>=0 && split<3 && index>=0,"bad split");
    return draw(pools[split],mix_seed(seed+split,index));
  }
  uint64_t prior(bool dark) const { return fnv1a(&counts[dark],sizeof(counts[dark])); }
  BeliefPackage model(bool dark) const { return {OpeningPrior(counts[dark],cfg.alpha)}; }
  explicit Panel() : seed(params.at("seed").integer()) {
    expect_value(params.at("schema").str()=="HV1-1" && cfg.nodes==params.at("champion_nodes").integer(),
                 "protocol");
    const auto open=parse_json(read_text("tests/do1/plan.json"));
    obs[0]=do1::Settings(open).obs_hash;
    obs[1]=cfg.obs_hash;
    std::vector<int> all;
    std::ifstream in(cfg.value.library);
    for (std::string line;std::getline(in,line);) {
      std::istringstream stream(line);
      int8_t row[kPiecesPerSeat];
      for (auto& r:row) {
        int x;
        expect_value(bool(stream>>x) && x>=Flag && x<RankCount,"library row");
        r=int8_t(x);
      }
      expect_value(valid_layout(row),"invalid deployment");
      all.push_back(int(rows.size()));
      std::copy_n(row,kPiecesPerSeat,rows.emplace_back().begin());
      keys.push_back(family(rows.back()));
    }
    expect_value(in.eof() && int(rows.size())==params.at("library_size").integer(),"library coverage");
    for (int i=0;i<4;++i) {
      auto a=draw(all,seed+i),b=v5::deal(cfg.value.library,seed+i,cfg.rules);
      expect_value(a.first==b.first && a.indices==b.indices,"dealer mismatch");
    }
    std::set<Layout> reserved[2],groups[3];
    for (int m=0;m<2;++m) {
      const auto j=m ? do2::plan() : open;
      const auto reserve=[&](const char* start,const char* n) {
        for (int i=0;i<j.at(n).integer();++i) {
          auto d=draw(all,j.at(start).integer()+i);
          for (const int p:d.indices) reserved[m].insert(keys[p]);
        }
      };
      reserve("probe_seed","probe_reserve"); reserve("pilot_seed","screen_cap");
      if (m) { reserve("trigger_seed","trigger_games"); reserve("ablation_seed","ablation_cap"); }
      for (int i:all) if (!reserved[m].count(keys[i])) {
        ++training[m];
        for (int j0=0;j0<kPiecesPerSeat;++j0) ++counts[m][j0][rows[i][j0]];
      }
    }
    expect_value(prior(false)==12098732333837744957ull && prior(true)==378460541336134822ull,
                 "historical champion prior drift");
    const int pct=params.at("hold_percent").integer();
    expect_value(pct>0 && pct<100,"split fraction");
    for (int i:all) {
      const bool held=reserved[0].count(keys[i]) && reserved[1].count(keys[i]);
      const auto h=mix_seed(seed,fnv1a(keys[i].data(),keys[i].size()));
      const int split=!held ? 0 : (int(h%100)<pct ? 2 : 1);
      pools[split].push_back(i); groups[split].insert(keys[i]);
    }
    for (int i=0;i<3;++i) {
      families[i]=int(groups[i].size());
      expect_value(families[i]>=100,"undersized pool");
      for (const auto& k:groups[i]) for (int j=0;j<i;++j)
        expect_value(!groups[j].count(k),"family leakage");
    }
  }
  void print() const {
    std::cout<<"{\"protocol\":\"HV1-1\",\"rules\":\""<<rules_hash(cfg.rules)
      <<"\",\"obs\":[\""<<obs[0]<<"\",\""<<obs[1]<<"\"],\"priors\":[\""<<prior(0)
      <<"\",\""<<prior(1)<<"\"],\"training\":["<<training[0]<<','<<training[1]
      <<"],\"rows\":["<<pools[0].size()<<','<<pools[1].size()<<','<<pools[2].size()
      <<"],\"families\":["<<families[0]<<','<<families[1]<<','<<families[2]<<"]}"<<std::endl;
  }
};

inline do1::Choice champion(const History& h,const BeliefPackage& b,const Config& cfg,bool dark) {
  if (dark) return do2::select(h,b,cfg,false);
  return do1::choose(h,b,cfg);
}
} // namespace hv
