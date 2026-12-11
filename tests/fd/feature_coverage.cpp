#include "../full_information_fixtures.h"
#include "../../sim/f1_features.h"
#include "../../sim/tactical_search.h"

int main(int argc,char** argv) {
  using namespace c5;
  try {
    Rules cw;
    std::string error;
    expect_value(argc==2 && parse_rules(read_text(argv[1]),cw,error),"invalid FD rule profile");
    expect_value(cw.flag_eliminates && !cw.eliminate_exhausted_movers,
                 "FD fixture needs flag elimination and no-move retirement");
    cw.ccw=false;
    auto ccw=cw;
    ccw.ccw=true;

    // Four flags and four attackers. Taking a flag strands the attacker in HQ.
    auto root=empty_position();
    root.to_move=0;
    for (int seat=0;seat<kSeats;++seat) put(root,seat,0,point(seat,5,1),Flag);
    constexpr int targets[]{3,2,1,0};
    for (int seat=0;seat<kSeats;++seat) put(root,seat,1,point(targets[seat],5,0),Platoon);

    static_assert(f1::feature_count==89);
    const auto x=f1::features(root,cw), y=f1::features(root,ccw);
    const auto identical=std::equal(x.begin(),x.end(),y.begin(),y.end());
    constexpr tactical::Limits limits{4,5000};
    const auto win=tactical::analyze(root,cw,limits), loss=tactical::analyze(root,ccw,limits);
    std::cout<<"{\"feature_count\":"<<x.size()<<",\"identical\":"<<(identical?"true":"false")
             <<",\"cw\":"<<win.value<<",\"ccw\":"<<loss.value
             <<",\"cw_nodes\":"<<win.nodes<<",\"ccw_nodes\":"<<loss.nodes<<"}\n";
    expect_value(identical && win.value==1 && loss.value==-1 &&
                 !win.budget_exhausted && !loss.budget_exhausted,
                 "FD direction counterexample was not proved");
    return 0;
  } catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 1;
  }
}
