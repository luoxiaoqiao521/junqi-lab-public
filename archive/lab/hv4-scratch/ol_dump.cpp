// OL0 data (diagnosis/training only): at every `stride`-th decision of recorded HV1 games, the mover's observation-only
// encoding (netdata2.h, HV3 beliefs in four-dark when HV3_MODEL is set), HV1's hand evaluation of that root, and the
// finished game's result. True identities go to a separate file as training labels only (never inputs).
// pos row: {pos_id, game index, ply, viewer, dark, hand eval, final (1/0/.5 for the viewer's team), result code} + features
// truth row: {pos_id} + 129 values in the viewer's rotated frame: true rank of a piece hidden from the viewer, else -1.
// Env OL_ALL_VIEWERS=1 writes a row for each of the four seats as viewer at every sampled ply.
// Usage: ol_dump <dir> <dark> <begin> <end> <stride> <workers> <out_prefix>   (writes <out>.pos, <out>.truth; stdout: one summary line)
#include "netdata2.h"
#include "record.h"
#include <deque>
#include <filesystem>
#include <future>

namespace hv2 {
constexpr int kTruthCols=1+kNodes;
struct Rows { std::vector<float> pos,truth; int split=-1; };

inline Rows dump_game(const Panel& panel,const FrozenParts& fp,const Record& r,int stride) {
  const auto d=panel.deal(r.split,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(fp.dark)),fp.dark);
  Rows out;
  out.split=r.split;
  int k=0;
  const int winner=r.result==int(Result::Team0Wins) ? 0 : r.result==int(Result::Team1Wins) ? 1 : -1;
  for (size_t t=0;t<r.moves.size() && s.result==Result::Ongoing;++t) {
    // OL_ALL_VIEWERS=1: one row per seat (search leaves have any seat to move), else only the mover's row.
#pragma warning(suppress:4996)
    static const bool all=std::getenv("OL_ALL_VIEWERS")!=nullptr;
    if (t%stride==0) for (int vv=0;vv<(all ? kSeats : 1);++vv) {
      const int v=all ? vv : s.to_move;
      const auto& h=seats[v].history;
      auto root=fp.root(h,seats[v].trace);
      if (const auto* b=hv3_belief()) {
        const auto prior=fp.dark ? do2::predict(h,fp.prior) : fp.prior.predict(h);
        b->apply(root,h,seats[v].trace,prior,fp.dark);
      }
      const float pos_id=float(r.index*1000+k++);
      std::vector<float> row(kPosCols2,0.f);
      const float final=winner<0 ? .5f : float(winner==team_of(v));
      const float hand=float(do1::evaluate(root,team_of(v),fp.policy.cfg,false));
      const float head[8]={pos_id,float(r.index),float(t),float(v),float(fp.dark),hand,final,float(r.result)};
      std::copy(head,head+8,row.begin());
      encode_nodes2(root,h,seats[v].trace,row.data()+8);
      encode_globals2(root,h,row.data()+8+kNodes*kNodeF2);
      out.pos.insert(out.pos.end(),row.begin(),row.end());
      std::vector<float> truth(kTruthCols,-1.f);
      truth[0]=pos_id;
      const auto& rot=Rotation::get().rot[v];
      for (int n=0;n<kNodes;++n) {
        const int owner=s.seat_at[n];
        if (owner>=0 && owner<kSeats && owner!=v && h.view.rank_at(n)==Unknown) truth[1+rot[n]]=float(s.rank_at[n]);
      }
      out.truth.insert(out.truth.end(),truth.begin(),truth.end());
    }
    const auto e=step(s,r.moves[t],panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(fp.dark)),e.move,e.outcome,fp.policy);
  }
  return out;
}

int run(int argc,char** argv) {
  expect_value(argc==8,"dir dark begin end stride workers out_prefix");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  const int begin=std::stoi(argv[3]),end=std::stoi(argv[4]),stride=std::stoi(argv[5]),workers=std::stoi(argv[6]);
  const std::string prefix=argv[7];
  std::ofstream pos(prefix+".pos",std::ios::binary),truth(prefix+".truth",std::ios::binary);
  std::deque<std::future<Rows>> active;
  int next=begin;
  long long rows=0,games=0,missing=0;
  std::array<long long,3> splits{};
  while (true) {
    while (int(active.size())<workers && next<end) {
      const auto file=Record::path(argv[1],dark,next++);
      if (!std::filesystem::exists(file)) { ++missing; continue; }
      active.push_back(std::async(std::launch::async,[&,file] { return dump_game(panel,fp,Record::load(file),stride); }));
    }
    if (active.empty()) break;
    const auto x=active.front().get();
    active.pop_front();
    pos.write(reinterpret_cast<const char*>(x.pos.data()),std::streamsize(x.pos.size()*sizeof(float)));
    truth.write(reinterpret_cast<const char*>(x.truth.data()),std::streamsize(x.truth.size()*sizeof(float)));
    rows+=(long long)(x.pos.size()/kPosCols2);
    ++games;
    if (x.split>=0 && x.split<3) ++splits[size_t(x.split)];
  }
  std::cout<<"{\"games\":"<<games<<",\"rows\":"<<rows<<",\"missing\":"<<missing<<",\"split\":["<<splits[0]<<','<<splits[1]<<','<<splits[2]<<"]}"<<std::endl;
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
