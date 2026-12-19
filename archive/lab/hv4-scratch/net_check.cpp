// Gates for the v2 net path. Usage:
//   net_check equal <model.bin> <pos.f32> <cand.f32> <n>   -> value and policy logits from stored rows (compare with Python)
//   net_check isolation <dark> <model.bin> <cases>          -> swapped hidden layouts behind one observation: identical move
//   net_check repeat <dark> <model.bin> <cases>             -> the same decision twice: identical move
#include "net2.h"

namespace hv2 {
int equal(char** argv) {
  const ExNet2 net(argv[2]);
  std::ifstream pos(argv[3],std::ios::binary),cand(argv[4],std::ios::binary);
  const int n=std::stoi(argv[5]);
  std::vector<float> row(kPosCols2),c(kCandCols2);
  cand.read(reinterpret_cast<char*>(c.data()),kCandCols2*4);
  for (int i=0;i<n && pos.read(reinterpret_cast<char*>(row.data()),kPosCols2*4);++i) {
    const float* x=row.data()+8;
    float ctx[32];
    const float v=net.root(x,x+size_t(kNodes)*kNodeF2,ctx);
    std::cout<<"V "<<row[0]<<' '<<v<<'\n';
    while (cand && c[0]==row[0]) {
      const float cx[6]={c[6],c[8],c[9],c[10],c[11],c[12]};
      std::cout<<"P "<<row[0]<<' '<<net.policy(x,ctx,int(c[1]),int(c[2]),cx)<<'\n';
      cand.read(reinterpret_cast<char*>(c.data()),kCandCols2*4);
    }
  }
  return 0;
}

int isolation(char** argv,bool repeat_only) {
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  const ExNet2 net(argv[3]);
  const NetPlayer player{fp,net};
  const auto& p=fp.policy;
  const int cases=std::stoi(argv[4]);
  int contacts=0;
  for (int i=0;i<cases;++i) {
    const int viewer=i%kSeats;
    Rng rng(mix_seed(panel.params.at("isolation").integer()+11,i));
    int8_t ranks[kSeats][kPiecesPerSeat];
    for (auto& r:ranks) generate_layout(r,rng);
    State a,b;
    const auto visibility=mode(p.dark);
    const int first=(viewer+1)%4;
    init_state(a,ranks,first,p.cfg.rules);
    const bool only=p.dark && i%3==0;
    for (int s=0;s<kSeats;++s) {
      const bool replace=only ? s==(viewer^2) : (p.dark && i%3==2 ? s!=viewer : team_of(s)!=team_of(viewer));
      if (replace && !repeat_only) generate_layout(ranks[s],rng);
    }
    init_state(b,ranks,first,p.cfg.rules);
    Seat x(observe(a,viewer,visibility),p.dark),y(observe(b,viewer,visibility),p.dark);
    contacts+=common_prefix(a,b,x,y,p,viewer,visibility,rng,1+4*(1+i%3))>0;
    expect_value(a.to_move==viewer && same_observation(x.history.view,y.history.view),"prefix mismatch");
    const auto u=player.choose(x),w=player.choose(y);
    expect_value(identical(u,w) && is_legal(a,u.move) && is_legal(b,u.move),"net path changed a choice under truth substitution");
  }
  std::cout<<"{\"stage\":\""<<(repeat_only ? "repeat" : "isolation")<<"\",\"dark\":"<<dark<<",\"cases\":"<<cases
           <<",\"collision_prefixes\":"<<contacts<<",\"identical\":true}"<<std::endl;
  return 0;
}

int run(int argc,char** argv) {
  expect_value(argc>=5,"see usage");
  const std::string stage=argv[1];
  if (stage=="equal" && argc==6) return equal(argv);
  expect_value((stage=="isolation" || stage=="repeat") && argc==5,"see usage");
  return isolation(argv,stage=="repeat");
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
