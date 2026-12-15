// Diagnosis: how well does HV1's reply law predict the opponent's actual next move?
// For each quiet move by seat o, take o's root belief, apply the move, build the reply law for the
// next mover (an enemy of o) and locate the actual reply. Aggregates only.
// Usage: reply_audit <dir> <dark> <begin> <end>
#include "record.h"
#include "frozen_parts.h"

namespace hv2 {
int run(int argc,char** argv) {
  expect_value(argc==5,"dir dark begin end");
  const Panel panel;
  const bool dark=std::stoi(argv[2])!=0;
  const FrozenParts fp(panel,dark);
  long long n=0,top1=0,top2=0,top4=0,found=0,miss_noseat=0,miss_nopiece=0,miss_route=0,miss_support=0;
  double nll=0;
  for (int i=std::stoi(argv[3]);i<std::stoi(argv[4]);++i) {
    const auto file=Record::path(argv[1],dark,i);
    if (!std::filesystem::exists(file)) continue;
    const auto r=Record::load(file);
    const auto d=panel.deal(r.split,r.index);
    State s;
    init_state(s,d.ranks,d.first,panel.cfg.rules);
    std::vector<Seat> seats;
    for (int j=0;j<kSeats;++j) seats.emplace_back(observe(s,j,mode(dark)),dark);
    for (size_t t=0;t+1<r.moves.size();++t) {
      const int o=s.to_move;
      const Move m=r.moves[t];
      if (t%2==0 && s.seat_at[m.to]<0) {
        auto root=fp.root(seats[o].history,seats[o].trace);
        const do1::Action a{m,all_evidence_ranks,1.};
        const auto branches=do1::contacts(root,a,panel.cfg.rules);
        if (branches.size()==1) {
          do2::expand(root,m,branches.front(),panel.cfg.rules,[&](const Position& child,double) {
            if (child.board.result!=Result::Ongoing) return;
            const ReplyLaw law(child,panel.cfg,false,fp.policy.options.temp);
            const Move next=r.moves[t+1];
            std::vector<double> w;
            double hit=-1;
            for (const auto& x:law.list) {
              w.push_back(x.action.weight);
              if (x.action.move==next) hit=std::max(hit,x.action.weight);
            }
            ++n;
            if (hit<0) {
              if (child.board.seat_at[next.from]!=child.board.to_move) { ++miss_noseat; return; }
              bool piece=false;
              for (const auto& x:law.list) piece|=x.action.move.from==next.from;
              if (!piece) ++miss_nopiece; else ++miss_route;
              if (!(do1::mask(child.at(next.from))&(1u<<s.rank_at[next.from]))) ++miss_support;
              return;
            }
            ++found;
            int better=0;
            for (double v:w) better+=v>hit;
            top1+=better<1; top2+=better<2; top4+=better<4;
            nll+=-std::log(std::max(hit,1e-9));
          });
        }
      }
      const auto e=step(s,m,panel.cfg.rules);
      for (int j=0;j<kSeats;++j) seats[j].advance(observe(s,j,mode(dark)),e.move,e.outcome,fp.policy);
      if (s.result!=Result::Ongoing) break;
    }
  }
  std::cout<<"{\"dark\":"<<dark<<",\"positions\":"<<n<<",\"in_list\":"<<double(found)/n<<",\"top1\":"<<double(top1)/n
           <<",\"top2\":"<<double(top2)/n<<",\"top4\":"<<double(top4)/n<<",\"nll_found\":"<<nll/std::max(found,1LL)<<",\"miss_wrong_seat\":"<<miss_noseat<<",\"miss_piece_absent\":"<<miss_nopiece<<",\"miss_route_absent\":"<<miss_route<<",\"miss_truth_outside_support\":"<<miss_support<<"}"<<std::endl;
  return 0;
}
} // namespace hv2

int main(int argc,char** argv) {
  try { return hv2::run(argc,argv); }
  catch (const std::exception& e) { std::cerr<<e.what()<<std::endl; return 1; }
}
