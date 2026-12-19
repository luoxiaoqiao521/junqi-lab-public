// OL1 parity and speed check: LeafModel (C++) logits for rows of an ol_leaf dump, and microseconds per evaluation.
// Usage: ol_check <model.bin> <rows.pos> <n>   (stdout: one logit per line, then a timing JSON line)
#include "leafnet.h"
#include <chrono>

namespace hv2 {
int run(int argc,char** argv) {
  expect_value(argc==4,"model rows n");
  const LeafModel m(argv[1]);
  std::ifstream in(argv[2],std::ios::binary);
  const int n=std::stoi(argv[3]);
  std::vector<float> row(size_t(8+kLeafIn));
  std::vector<std::vector<float>> xs;
  for (int i=0;i<n && in.read(reinterpret_cast<char*>(row.data()),std::streamsize(row.size()*sizeof(float)));++i)
    xs.emplace_back(row.begin()+8,row.end());
  for (const auto& x:xs) std::cout<<m.logit(x.data())<<'\n';
  const auto t0=std::chrono::steady_clock::now();
  double sink=0;
  for (int r=0;r<20;++r) for (const auto& x:xs) sink+=m.logit(x.data());
  const double us=std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-t0).count()/(20.*double(xs.size()));
  std::cout<<"{\"rows\":"<<xs.size()<<",\"us_per_eval\":"<<us<<",\"sink\":"<<(sink!=0)<<"}"<<std::endl;
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
