"""Schedule complete games dynamically, drain in original order. No changes to search, labels or sampling."""
from pathlib import Path

d = Path('build/scratch_voi')
s = (d / 'ol_leaf.cpp').read_text(encoding='utf-8')
s = s.replace('#include <deque>','#include <atomic>')
a = s.index('  std::deque<std::future<std::vector<float>>> active;')
b = s.index('    pos.write(', a)
s = s[:a] + '''  expect_value(begin>=0 && end>begin && workers==32,"pool parameters");
  std::vector<std::promise<std::vector<float>>> output(size_t(end-begin));
  std::atomic<int> next{begin};
  std::vector<std::future<void>> pool;
  for (int j=0;j<workers;++j) pool.push_back(std::async(std::launch::async,[&] {
    for (;;) {
      const int i=next.fetch_add(1);
      if (i>=end) return;
      auto& promise=output[i-begin];
      try {
        const auto r=Record::load(Record::path(argv[1],dark,i));
        expect_value(r.dark==1 && r.split==int(std::string(argv[1])=="h5") && r.index==i,"record mismatch");
        if (r.result==int(Result::Truncated)) { promise.set_value({}); continue; }
        expect_value(r.result>=1 && r.result<=int(Result::Draw),"unexpected training result");
        promise.set_value(dump_game(panel,fp,r,stride,per));
      } catch (...) { promise.set_exception(std::current_exception()); }
    }
  }));
  long long rows=0,games=0;
  for (auto& promise:output) {
    const auto x=promise.get_future().get();
''' + s[b:]
s = s.replace('  pos.close();','  for (auto& f:pool) f.get();\n  pos.close();')
(d/'ol_pool.cpp').write_text(s,encoding='utf-8')
