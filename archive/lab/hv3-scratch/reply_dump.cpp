// Training rows for a learned reply model (referee side). After each quiet move by seat o, build o's
// belief position and HV1's reply law for the next mover; one row per candidate reply, label = whether
// the opponent actually played it. Features are from o's own view only.
// Usage: reply_dump <dir> <dark> <begin> <end> <workers> <out.f32>
#include "record.h"
#include "frozen_parts.h"
#include <deque>
#include <future>

namespace hv2 {
constexpr int kReplyCols=40;

inline int hq_distance(int n,int side) {
  const auto& m=v5::detail::move_dist().piece;
  int d=99;
  for (int e=side^1;e<kSeats;e+=2) for (int j=0;j<2;++j) d=std::min(d,int(m[n][bd1::hq(e,j)]));
  return d;
}

inline void candidate_rows(std::vector<float>& out,int game,int ply,int pos_id,const Position& child,const ReplyLaw& law,
                           const Activity& trace,Move next) {
  std::vector<double> w;
  for (const auto& x:law.list) w.push_back(x.action.weight);
  const int side=team_of(child.board.to_move);
  for (size_t i=0;i<law.list.size();++i) {
    const auto& x=law.list[i];
    const Move m=x.action.move;
    int rank=0;
    for (double v:w) rank+=v>w[i];
    double piece_w=0;
    for (const auto& y:law.list) if (y.action.move.from==m.from) piece_w+=y.action.weight;
    const auto& alpha=child.at(m.from);
    const bool hit=child.board.seat_at[m.to]>=0;
    const Row target=hit ? child.shared(m.to) : Row{};
    const auto& a=Board::get().node(m.from);
    const auto& b=Board::get().node(m.to);
    const auto& t=trace.at[m.from];
    std::array<float,kReplyCols> f{};
    int k=0;
    for (double v:{double(game),double(ply),double(pos_id),double(m==next),x.action.weight,std::log(std::max(x.action.weight,1e-9)),
                   double(rank),double(law.list.size()),piece_w,x.gain,
                   alpha[Division]+alpha[Corps]+alpha[Marshal],alpha[Engineer],alpha[Bomb],alpha[Regiment]+alpha[Brigade],
                   double(hit),target[Division]+target[Corps]+target[Marshal],target[Flag],target[Mine]+target[Bomb],
                   double(a.gr),double(a.gc),double(b.gr),double(b.gc),double(a.rail && b.rail),double(std::abs(a.gr-b.gr)+std::abs(a.gc-b.gc)),
                   double(hq_distance(m.from,side)),double(hq_distance(m.to,side)),double(b.kind),double(b.seat==child.board.to_move),
                   double(t.moves),double(t.last<0 ? -1 : ply-t.last),double(t.hits),double(t.defences),t.surprise}) f[k++]=float(v);
    out.insert(out.end(),f.begin(),f.end());
  }
}

inline std::vector<float> game_rows(const Panel& panel,const FrozenParts& fp,const Record& r) {
  const auto d=panel.deal(r.split,r.index);
  State s;
  init_state(s,d.ranks,d.first,panel.cfg.rules);
  std::vector<Seat> seats;
  seats.reserve(kSeats);
  for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(fp.dark)),fp.dark);
  std::vector<float> out;
  int pos_id=0;
  for (size_t t=0;t+1<r.moves.size() && s.result==Result::Ongoing;++t) {
    const int o=s.to_move;
    const Move m=r.moves[t];
    if (s.seat_at[m.to]<0) {
      auto root=fp.root(seats[o].history,seats[o].trace);
      const auto branches=do1::contacts(root,do1::Action{m,all_evidence_ranks,1.},panel.cfg.rules);
      if (branches.size()==1)
        do2::expand(root,m,branches.front(),panel.cfg.rules,[&](const Position& child,double) {
          const Move next=r.moves[t+1];
          if (child.board.result!=Result::Ongoing || child.board.seat_at[next.from]!=child.board.to_move) return;
          const ReplyLaw law(child,panel.cfg,false,fp.policy.options.temp);
          candidate_rows(out,r.index*1000+pos_id,int(t),pos_id,child,law,seats[o].trace,next);
          ++pos_id;
        });
    }
    const auto e=step(s,m,panel.cfg.rules);
    for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(fp.dark)),e.move,e.outcome,fp.policy);
  }
  return out;
}

int run(int argc,char** argv) {
  expect_value(argc==7,"dir dark begin end workers out");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  const int begin=std::stoi(argv[3]),end=std::stoi(argv[4]),workers=std::stoi(argv[5]);
  std::ofstream out(argv[6],std::ios::binary);
  std::deque<std::future<std::vector<float>>> active;
  int next=begin,games=0;
  long long rows=0;
  while (true) {
    while (int(active.size())<workers && next<end) {
      const auto file=Record::path(argv[1],dark,next++);
      if (!std::filesystem::exists(file)) continue;
      active.push_back(std::async(std::launch::async,[&,file] { return game_rows(panel,fp,Record::load(file)); }));
    }
    if (active.empty()) break;
    const auto x=active.front().get();
    active.pop_front();
    out.write(reinterpret_cast<const char*>(x.data()),std::streamsize(x.size()*sizeof(float)));
    rows+=x.size()/kReplyCols; ++games;
  }
  std::cout<<"{\"games\":"<<games<<",\"rows\":"<<rows<<",\"cols\":"<<kReplyCols<<"}"<<std::endl;
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
