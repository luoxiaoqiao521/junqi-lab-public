// OL1 data (training labels only): at every `stride`-th decision of recorded games, run the frozen-HV1 search on the
// mover's root (HV3 beliefs in four-dark when HV3_MODEL is set) and keep a deterministic sample of the leaf positions it
// evaluates, encoded from the root mover's view with LeafEnc (the encoder used at inference), plus the root itself.
// Row: {game index, root ply, leaf ply, viewer, side to move, hand eval (viewer's team), final (1/0/.5), is_root} + kLeafIn.
// Usage: ol_leaf <dir> <dark> <begin> <end> <stride> <leaves_per_decision> <workers> <out.pos>   (stdout: summary line)
#include "leafnet.h"
#include "record.h"
#include <deque>
#include <filesystem>
#include <future>

namespace hv2 {
constexpr int kLeafCols=8+kLeafIn;

struct Collector final : LeafHook {
  const LeafEnc& enc; int seat; double keep; uint64_t key; long long calls=0;
  std::vector<float>* out; std::array<float,8> head;
  Collector(const LeafEnc& e,int s,double k,uint64_t kk,std::vector<float>* o,std::array<float,8> h) : enc(e),seat(s),keep(k),key(kk),out(o),head(h) {}
  double leaf(const Position& p,double hand) override {
    const uint64_t z=mix_seed(key,uint64_t(calls++));
    if (double(z>>11)*(1.0/9007199254740992.0)<keep) {
      auto h=head; h[2]=float(p.board.ply); h[4]=float(p.board.to_move); h[5]=float(hand); h[7]=0.f;
      const size_t at=out->size();
      out->resize(at+size_t(kLeafCols));
      std::copy(h.begin(),h.end(),out->begin()+std::ptrdiff_t(at));
      float* x=out->data()+at+8;
      enc.encode(p,seat,x,x+size_t(kNodes)*kNodeF2);
    }
    return hand;
  }
};

inline std::vector<float> dump_game(const Panel& panel,const FrozenParts& fp,const Record& r,int stride,int per) {
  const auto d=panel.deal(r.split,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(fp.dark)),fp.dark);
  std::vector<float> out;
  const int winner=r.result==int(Result::Team0Wins) ? 0 : r.result==int(Result::Team1Wins) ? 1 : -1;
  for (size_t t=0;t<r.moves.size() && s.result==Result::Ongoing;++t) {
    if (t%stride==0) {
      const int v=s.to_move;
      const auto& h=seats[v].history;
      auto root=fp.root(h,seats[v].trace);
      if (const auto* b=hv3_belief()) {
        const auto prior=fp.dark ? do2::predict(h,fp.prior) : fp.prior.predict(h);
        b->apply(root,h,seats[v].trace,prior,fp.dark);
      }
      const LeafEnc enc(root,h,seats[v].trace);
      const float final=winner<0 ? .5f : float(winner==team_of(v));
      const std::array<float,8> head{float(r.index),float(t),float(t),float(v),float(v),
                                     float(do1::evaluate(root,team_of(v),fp.policy.cfg,false)),final,1.f};
      const size_t at=out.size();
      out.resize(at+size_t(kLeafCols));
      std::copy(head.begin(),head.end(),out.begin()+std::ptrdiff_t(at));
      enc.encode(root,v,out.data()+at+8,out.data()+at+8+size_t(kNodes)*kNodeF2);
      Collector c{enc,v,double(per)/3100.,mix_seed(uint64_t(r.index)*7919u,uint64_t(t)),&out,head};
      Search search{fp.policy.cfg,fp.policy.options,v,team_of(v),fp.dark};
      search.leaf=&c;
      search.choose(root);
    }
    const auto e=step(s,r.moves[t],panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(fp.dark)),e.move,e.outcome,fp.policy);
  }
  return out;
}

int run(int argc,char** argv) {
  expect_value(argc==9,"dir dark begin end stride leaves_per_decision workers out.pos");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  const int begin=std::stoi(argv[3]),end=std::stoi(argv[4]),stride=std::stoi(argv[5]),per=std::stoi(argv[6]),workers=std::stoi(argv[7]);
  std::ofstream pos(argv[8],std::ios::binary);
  std::deque<std::future<std::vector<float>>> active;
  int next=begin;
  long long rows=0,games=0;
  while (true) {
    while (int(active.size())<workers && next<end) {
      const auto file=Record::path(argv[1],dark,next++);
      if (!std::filesystem::exists(file)) continue;
      active.push_back(std::async(std::launch::async,[&,file] { return dump_game(panel,fp,Record::load(file),stride,per); }));
    }
    if (active.empty()) break;
    const auto x=active.front().get();
    active.pop_front();
    pos.write(reinterpret_cast<const char*>(x.data()),std::streamsize(x.size()*sizeof(float)));
    rows+=(long long)(x.size()/kLeafCols);
    ++games;
  }
  std::cout<<"{\"games\":"<<games<<",\"rows\":"<<rows<<"}"<<std::endl;
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
