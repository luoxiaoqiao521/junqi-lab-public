#include "full_information_fixtures.h"
#include <bitset>
#include <chrono>

namespace c5 {
using Clock=std::chrono::steady_clock;
using SideCount = std::array<int,3>;

struct PolicyAudit {
  int preserved=0, regressed_wins=0, winning_moves=0, regret=0, sign_matches=0;
  int root_sign_matches=0, candidate_sign_matches=0, candidates=0;
};

State panel_root(int shape,int seat) {
  const int enemy=(seat+1)%kSeats, ally=(seat+2)%kSeats, far_enemy=(seat+3)%kSeats;
  auto state=two_flags(seat);
  const int attack_tiles[]{point(seat,3,1),point(enemy,4,2),point(seat,4,2),point(enemy,4,1),
                           point(enemy,0,2),point(seat,4,1)};
  const int defense_tiles[]{point(enemy,3,3),point(enemy,3,1),point(seat,4,1),point(enemy,4,0),
                            point(enemy,0,0),point(seat,4,2)};
  const int attacker[]{Platoon,Corps,Regiment,Engineer,Brigade,Bomb};
  const int defender[]{Marshal,Bomb,Company,Regiment,Marshal,Bomb};
  put(state,seat,1,attack_tiles[shape],attacker[shape]);
  put(state,enemy,1,defense_tiles[shape],defender[shape]);
  if (shape>=3) {
    put(state,ally,0,point(ally,4,2),Company);
    put(state,far_enemy,0,point(far_enemy,4,2),Platoon);
  }
  return state;
}

int sign(int score) {return (score>0)-(score<0);}

void grade(const State& root,const Rules& rules,const Solved& answer,bool evidence,PolicyAudit& total,uint64_t seed) {
  const auto view=observe(root,root.to_move,IdentityVisibility::AllIdentities);
  const OpeningMarks marks(view,false);
  const auto mode=simulation_policy(evidence ? "flag-route-evidence" : "flag-route");
  const DecisionScorer scorer(view,rules,mode,&marks);
  const int perspective=view.team(root.to_move)==0 ? 1 : -1;
  const int value=perspective*answer.value;
  Rng rng(seed);
  Move choice;
  expect_value(scorer.choose(rng,choice),"endgame policy found no move");
  for (const auto& item : answer.moves) {
    const int local=perspective*item.value;
    const int estimate=sign(scorer.score(item.move).total());
    ++total.candidates;
    total.candidate_sign_matches+=estimate==local;
    if (!(item.move==choice)) continue;
    total.preserved+=value==local;
    total.sign_matches+=estimate==local;
    total.root_sign_matches+=estimate==value;
    if (value!=local)
      std::cout << "DOWNGRADE " << (seed-12065000)/kSeats << '-' << int(root.to_move)
                << " evidence " << evidence << " move " << int(choice.from) << ' ' << int(choice.to)
                << " value " << value << " to " << local << '\n';
    if (value!=1) continue;
    if (local==1) {
      ++total.winning_moves;
      expect_value(item.distance>=answer.distance,"winning alternative beat the oracle's shortest forced win");
      total.regret+=item.distance-answer.distance;
    } else ++total.regressed_wins;
  }
}

double elapsed_us(Clock::time_point start) {
  return std::chrono::duration<double,std::micro>(Clock::now()-start).count();
}

void panel(const Rules& profile) {
  std::array<PolicyAudit,2> totals{};
  std::vector<double> times;
  SideCount wdl{};
  size_t peak=0;
  uint64_t nodes=0;
  for (int shape=0;shape<6;++shape) for (int seat=0;seat<kSeats;++seat) {
    const auto rules=oracle_rules(profile,2+shape%3);
    const auto root=panel_root(shape,seat);
    const auto start=Clock::now();
    EndgameSolver solver(rules);
    const auto result=solver.solve(root);
    times.push_back(elapsed_us(start));
    peak=std::max(peak,solver.table_peak());
    nodes+=solver.nodes();
    const int perspective=team_of(seat)==0 ? 1 : -1;
    ++wdl[1+perspective*result.value];
    for (size_t p=0;p<totals.size();++p)
      grade(root,rules,result,p!=0,totals[p],12065000+static_cast<uint64_t>(shape*kSeats+seat));
    std::cout << "ROOT " << shape << '-' << seat << ' ' << rules.no_progress_limit << ' '
              << result.value*perspective << ' ' << result.distance << ' ' << result.optimal.size() << '\n';
  }
  std::sort(times.begin(),times.end());
  std::cout << "PANEL " << times.size() << " WDL " << wdl[2] << ' ' << wdl[1] << ' ' << wdl[0]
            << " nodes " << nodes << " p50_us " << times[times.size()/2-1]
            << " p95_us " << times[(95*times.size()+99)/100-1] << " tt_peak_bytes " << peak << '\n';
  for (size_t p=0;p<totals.size();++p) {
    const auto& t=totals[p];
    std::cout << "POLICY " << p << " preserved " << t.preserved << " wins_lost " << t.regressed_wins
              << " wins_kept " << t.winning_moves << " regret_sum " << t.regret
              << " sign_choice " << t.sign_matches << " sign_root " << t.root_sign_matches
              << " sign_all " << t.candidate_sign_matches << '/' << t.candidates << '\n';
  }
}

struct CaptureRecord {
  std::array<int,4> trials{}, unknown{};
  uint64_t pair_nodes=0;
  int k=0;
  std::array<int,4> ranks{Unknown,Unknown,Unknown,Unknown}, origins{kNone,kNone,kNone,kNone};
  Move first;
};

bool trial(const Rules& rules,int target,int defender,const std::array<int,4>& origins,
           const std::array<int,4>& ranks,int k,bool contact,CaptureRecord& rec) {
  for (int i=0;i<k;++i)
    if (origins[i]==target || !can_leave_node(ranks[i],origins[i])) return false;
  auto state=empty_position();
  for (int i=0;i<k;++i) put(state,0,i,origins[i],ranks[i]);
  put(state,1,0,target,defender);
  std::vector<Move> moves;
  legal_moves(state,moves);
  if (moves.empty()) return false;
  if (!contact && std::any_of(moves.begin(),moves.end(),[&](Move move){return move.to==target;})) return false;
  ++rec.trials[k-1];
  EndgameSolver solver(rules,{true,false,k==2 ? 20000u : 2000000u},kPiecesPerSeat);
  try {
    for (Move move : moves) {
      auto child=state;
      step(child,move,rules);
      if (solver.value(child)!=1) continue;
      rec.k=k;
      std::copy_n(ranks.begin(),k,rec.ranks.begin());
      std::copy_n(origins.begin(),k,rec.origins.begin());
      rec.first=move;
      break;
    }
  } catch (const Inconclusive&) {
    ++rec.unknown[k-1];
  }
  if (k==2) rec.pair_nodes+=solver.nodes();
  return rec.k!=0;
}

std::vector<int> nearby(int target) {
  const auto& board=Board::get();
  std::bitset<kNodes> seen;
  std::vector<int> nodes{target};
  seen.set(target);
  for (size_t i=0;i<nodes.size() && nodes.size()<13;++i)
    for (int next : board.road(nodes[i])) if (!seen.test(next)) {
      seen.set(next);
      nodes.push_back(next);
      if (nodes.size()==13) break;
    }
  nodes.erase(nodes.begin());
  return nodes;
}

CaptureRecord capture_case(const Rules& rules,int target,int defender,bool contact) {
  CaptureRecord out;
  for (int rank : {Marshal,Bomb,Engineer,Corps,Division,Brigade,Regiment,Battalion,Company,Platoon})
    for (int start=0;start<kNodes;++start)
      if (trial(rules,target,defender,{start,kNone},{rank,Unknown},1,contact,out)) return out;
  const auto local=nearby(target);
  for (size_t i=0;i<local.size();++i) for (size_t j=i+1;j<local.size();++j)
    for (int a : {Marshal,Bomb,Engineer,Corps}) for (int b : {Marshal,Bomb,Engineer,Corps}) {
      if (a==b && kRankCount[a]<2) continue;
      if (out.pair_nodes>=2000000 ||
          trial(rules,target,defender,{local[i],local[j]},{a,b},2,contact,out)) return out;
    }
  return out;
}

std::array<int,4> camp_exits(int target) {
  const auto& board=Board::get();
  std::array<int,4> exits{};
  size_t count=0;
  for (int next : board.road(target)) {
    if (board.node(next).kind!=NodeKind::Camp) continue;
    exits.at(count++)=next;
    auto proof=empty_position();
    const auto& adjacent=board.road(next);
    const auto ordinary=std::find_if(adjacent.begin(),adjacent.end(),
      [&](int n){return board.node(n).kind==NodeKind::Post;});
    expect_value(ordinary!=adjacent.end(),"protected escape lacks an ordinary exit");
    put(proof,1,0,target,Engineer);
    expect_value(can_enter(StateView{proof},1,next),"empty camp exit was not legal");
    put(proof,1,1,next,Engineer);
    put(proof,0,0,*ordinary,Marshal);
    expect_value(!can_enter(StateView{proof},0,next) && can_enter(StateView{proof},1,*ordinary),
                 "camp protection or ordinary escape edge changed");
  }
  expect_value(count==exits.size(),"center camp lacks four protected exits");
  return exits;
}

CaptureRecord camp_capture(const Rules& rules,int target,int defender) {
  const auto exits=camp_exits(target);
  const auto& board=Board::get();
  CaptureRecord out;
  for (size_t gap=0;gap<exits.size();++gap) for (int start : board.road(exits[gap])) {
    if (std::find(exits.begin(),exits.end(),start)!=exits.end()) continue;
    auto positions=exits;
    positions[gap]=start;
    std::array<int,4> ranks{Bomb,Brigade,Corps,Marshal};
    do {
      if (trial(rules,target,defender,positions,ranks,4,false,out)) return out;
    } while (std::next_permutation(ranks.begin(),ranks.end()));
  }
  return out;
}

void capture(const Rules& profile) {
  const auto rules=oracle_rules(profile,3);
  const int targets[]{point(1,0,2),point(1,5,0),point(1,1,2),point(1,2,2)};
  const char* terrain[]{"rail","road","camp-adjacent","camp-interior"};
  for (size_t i=0;i<std::size(targets);++i)
    for (int defender : {Engineer,Platoon,Marshal})
      for (bool contact : {true,false}) {
        if (i==3 && !contact) continue; // Entering an occupied camp is always forbidden.
        const auto out=i==3 ? camp_capture(rules,targets[i],defender) : capture_case(rules,targets[i],defender,contact);
        std::cout << "CAPTURE " << terrain[i] << ' ' << targets[i] << " rank " << defender
                  << " initial_contact_allowed " << contact << " min_or_none " << out.k
                  << " pair_nodes " << out.pair_nodes << " lower_bound " << (i==3 ? 4 : 1);
        const char* fields[]{"trials","unknown","attackers","origins"};
        size_t field=0;
        for (const auto& values : {out.trials,out.unknown,out.ranks,out.origins}) {
          std::cout << ' ' << fields[field++];
          for (int v : values) std::cout << ' ' << v;
        }
        std::cout << " first " << int(out.first.from) << ' ' << int(out.first.to) << '\n';
      }
}
}

int main(int argc,char** argv) {
  using namespace c5;
  try {
    expect_value(argc==3 || argc==5,
                 "usage: full_information_endgame_bench RULES --panel | --capture | --fixtures FULL REVEAL");
    Rules rules;
    std::string error;
    expect_value(parse_rules(read_text(argv[1]),rules,error),"invalid oracle diagnostic rules");
    const std::string command=argv[2];
    if (argc==5 && command=="--fixtures") {
      visibility_control(rules,read_text(argv[3]),read_text(argv[4]));
      geometry_control(rules);
      known_answers(rules);
      search_controls(rules);
      exchange_controls(rules);
      lost_win_regressions(rules);
    } else if (argc==3 && command=="--panel") panel(rules);
    else if (argc==3 && command=="--capture") capture(rules);
    else throw std::invalid_argument("unsupported oracle benchmark command");
    return 0;
  } catch (const std::exception& error) {
    std::cerr << "ERROR: " << error.what() << '\n';
    return 1;
  }
}
