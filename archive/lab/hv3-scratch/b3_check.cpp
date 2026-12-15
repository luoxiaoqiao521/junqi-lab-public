// Check: C++ multiclass scoring equals LightGBM raw scores on dumped rows.
#include "belief3.h"
int main(int,char** argv) {
  try {
    const hv2::Multi m(argv[1]);
    std::ifstream in(argv[2],std::ios::binary);
    hv2::ProbeRow f;
    for (int i=0;i<std::stoi(argv[3]);++i) {
      in.read(reinterpret_cast<char*>(f.data()),sizeof(f));
      const auto r=m.raw(hv2::model_input(f));
      for (double x:r) std::cout<<x<<' ';
      std::cout<<'\n';
    }
  } catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
