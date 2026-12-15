#include "study.h"
#include "horizon.h"
#include "methods.h"
#include "power.h"

int main(int argc,char** argv) try {
  using namespace forge;
  require(argc>=2,"missing mode");
  const std::string mode=argv[1];
  settings();
  std::cout<<std::setprecision(17);
  if (mode=="census") { census(std::cin); return 0; }
  if (mode=="power") { power(); return 0; }
  int deal;
  while (std::cin>>deal) {
    Case x{};
    x.deal=deal;
    x.read(std::cin);
    std::cout<<'{';
    if (mode=="pilot") pilot(x);
    else if (mode=="extract") extract(x);
    else if (mode=="probe") {
      int ply;
      require(bool(std::cin>>ply),"missing probe root");
      probe(x,ply,read_move(std::cin));
    }
    else if (mode=="horizon") horizon(x);
    else if (mode=="rise") rise(x);
    else if (mode=="refine") {
      int bound;
      require(bool(std::cin>>bound),"missing boundary");
      refine(x,bound);
    }
    else if (mode=="methods" && argc==3) methods(x,std::stoi(argv[2]));
    else if (mode=="battery") {
      int ply;
      require(bool(std::cin>>ply),"missing tactic");
      battery(x,ply);
    }
    else throw std::invalid_argument("unknown study mode");
    std::cout<<"}\n";
  }
  require(std::cin.eof(),"invalid archive");
  return 0;
} catch (const std::exception& e) {
  std::cerr<<e.what()<<'\n';
  return 1;
}
