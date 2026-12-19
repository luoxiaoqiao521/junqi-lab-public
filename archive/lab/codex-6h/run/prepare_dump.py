"""Make the preregistered leaf collector fail closed on missing games and exclude truncations."""
from pathlib import Path

base = Path('archive/lab/hv4-scratch')
work = Path('build/scratch_voi')
src = (base / 'ol_leaf.cpp').read_text(encoding='utf-8')
src = src.replace('if (!std::filesystem::exists(file)) continue;', '''expect_value(std::filesystem::exists(file),"missing input record");''')
src = src.replace('return dump_game(panel,fp,Record::load(file),stride,per);', '''const auto r=Record::load(file);
        expect_value(r.dark==1 && r.split==int(std::string(argv[1])=="h5") && file==Record::path(argv[1],r.dark,r.index),"record mismatch");
        if (r.result==int(Result::Truncated)) return std::vector<float>{};
        expect_value(r.result>=1 && r.result<=int(Result::Draw),"unexpected training result");
        return dump_game(panel,fp,r,stride,per);''')
src = src.replace('++games;', 'games+=!x.empty();')
src = src.replace('  std::cout<<', '''  pos.close();
  expect_value(bool(pos) && rows>0 && hv3_belief(),"missing HV3 or truncated file");
  std::cout<<''')
assert 'missing input record' in src and 'Result::Truncated' in src and 'pos.close' in src
(work / 'ol_leaf.cpp').write_text(src, encoding='utf-8')
src = (base / 'ol_check.cpp').read_text(encoding='utf-8')
src = src.replace('for (const auto& x:xs) std::cout<<m.logit(x.data())', '''expect_value(int(xs.size())==n,"short parity sample");
  for (const auto& x:xs) {
    expect_value(std::abs(m.logit(x.data())-m.scalar_logit(x.data()))<1e-8,"AVX2 mismatch");
  }
  for (const auto& x:xs) std::cout<<std::setprecision(15)<<m.logit(x.data())''')
assert 'AVX2 mismatch' in src
(work / 'ol_check.cpp').write_text(src, encoding='utf-8')
