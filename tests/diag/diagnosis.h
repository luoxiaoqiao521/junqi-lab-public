#pragma once
// Offline referee helpers. Work in the checkout with the frozen panel assets.
// Never echo a path, data row, move or opponent identity on failure.
#include "../hv2/record.h"
#include <charconv>
#include <deque>
#include <future>
#include <map>

namespace diag {
using namespace hv;

struct Arguments {
  std::map<std::string,std::string> values;
  Arguments(int argc,char** argv) {
    expect_value(argc%2==1,"expected --key value pairs");
    for (int i=1;i<argc;i+=2) {
      const std::string key=argv[i];
      expect_value(key.rfind("--",0)==0 && values.emplace(key,argv[i+1]).second,"invalid or duplicate option");
    }
    std::filesystem::current_path(take("--assets","."));
  }
  std::string take(const std::string& key,const std::string& fallback) {
    auto item=values.extract(key);
    return item.empty() ? fallback : item.mapped();
  }
  template<typename T>
  T number(const std::string& key,T fallback,T low,T high) {
    const auto text=take(key,std::to_string(fallback));
    T x{};
    const auto end=text.data()+text.size();
    const auto read=std::from_chars(text.data(),end,x);
    expect_value(read.ec==std::errc{} && read.ptr==end && x>=low && x<=high,"missing or invalid numeric option");
    return x;
  }
  void finish() const { expect_value(values.empty(),"unknown option"); }
};

struct Range {
  bool dark;
  int begin,end,workers;
  explicit Range(Arguments& args) :
    dark(args.number("--dark",-1,0,1)!=0),begin(args.number("--begin",-1,0,1000000000)),
    end(args.number("--end",-1,begin+1,1000000001)),workers(args.number("--workers",1,1,32)) {}
};

// Dispatch in parallel, reduce in index order, publish nothing until all jobs succeeded.
template<class Compute,class Consume>
void ordered(int count,int workers,Compute compute,Consume consume) {
  std::deque<std::future<decltype(compute(0))>> active;
  for (int next=0;next<count || !active.empty();) {
    while (int(active.size())<workers && next<count)
      active.push_back(std::async(std::launch::async,compute,next++));
    consume(active.front().get());
    active.pop_front();
  }
}

inline void header(const char* kind,const Range& range,const Panel& panel) {
  std::cout<<"{\"diagnosis\":\""<<kind<<"\",\"schema\":\"DG1-1\",\"dark\":"<<range.dark
           <<",\"split\":1,\"begin\":"<<range.begin<<",\"end\":"<<range.end
           <<",\"rules\":\""<<rules_hash(panel.cfg.rules)<<"\",\"obs\":\""<<panel.obs[range.dark]
           <<"\",\"panel_seed\":\""<<panel.seed<<"\"";
}

template<class T,size_t N>
void array(const std::array<T,N>& a) {
  std::cout<<'[';
  for (size_t i=0;i<N;++i) std::cout<<(i ? "," : "")<<a[i];
  std::cout<<']';
}

inline State deal(const Panel& panel,int index) {
  const auto d=panel.deal(1,index);
  State state{};
  init_state(state,d.ranks,d.first,panel.cfg.rules);
  return state;
}

inline hv2::Record record(const std::string& dir,bool dark,int index) {
  expect_value(!dir.empty() && dir.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
               ==std::string::npos,"invalid record set");
  const auto path=hv2::Record::path(dir,dark,index);
  auto r=hv2::Record::load(path);
  expect_value(r.dark==int(dark) && r.index==index && r.split==1 &&
               std::filesystem::file_size(path)==5*sizeof(int)+r.moves.size()*sizeof(Move),"record mismatch");
  return r;
}

inline void complete(const State& state,const hv2::Record& r) {
  expect_value(state.result!=Result::Ongoing && int(state.result)==r.result,"incomplete or divergent replay");
}

inline int execute(int argc,char** argv,void (*run)(Arguments&)) {
  try {
    Arguments args(argc,argv);
    run(args);
    return 0;
  } catch (const std::filesystem::filesystem_error&) {
    std::cerr<<"diagnosis: assets or record unavailable\n";
  } catch (const std::exception&) {
    // Library exceptions may include the input file name.
    std::cerr<<"diagnosis: invalid options, asset or replay\n";
  } catch (...) {
    std::cerr<<"diagnosis: search could not complete\n";
  }
  return 1;
}
} // namespace diag
