// Reuse D1's native replay and settlement checks without running its tactical probes.
#define main d1_autopsy_main
#include "../d1/autopsy.cpp"
#undef main
#include "../full_information_fixtures.h"

namespace pe {
using namespace jq;
using Counts=std::array<int,2>;
using Metrics=std::map<std::string,Counts>;

void add(Metrics& row,const std::string& key,int numerator,int denominator=1) {
  auto& counts=row[key];
  counts[0]+=numerator;
  counts[1]+=denominator;
}

struct Position {
  std::array<int,kSeats> engineers{}, flags{kNone,kNone,kNone,kNone};
  explicit Position(const State& state) {
    for (int node=0;node<kNodes;++node) {
      if (state.rank_at[node]==Engineer) ++engineers[state.seat_at[node]];
      if (state.rank_at[node]==Flag) flags[state.seat_at[node]]=node;
    }
  }
};

std::bitset<kNodes> near_flag(int flag) {
  const auto& board=Board::get();
  std::bitset<kNodes> zone;
  zone.set(flag);
  for (int first:board.road(flag)) {
    zone.set(first);
    for (int second:board.road(first)) zone.set(second);
  }
  return zone;
}

struct Economy {
  using Seats=std::array<Metrics,kSeats>;
  Seats seats;
  std::array<int,kSeats> pending{kNone,kNone,kNone,kNone};
  std::array<int,kPieces> last_contact;
  bool entered=false;
  std::array<std::bitset<kNodes>,kSeats> zones;

  explicit Economy(const Position& opening) {
    last_contact.fill(kNone);
    for (int owner=0;owner<kSeats;++owner) zones[owner]=near_flag(opening.flags[owner]);
  }

  void attack(const State& state,const Position& pos,const StepInfo& event) {
    const int actor=event.seat, side=team_of(actor);
    if (entered) return;
    for (int enemy=1-side;enemy<kSeats;enemy+=2) {
      if (pos.flags[enemy]==kNone || !zones[enemy][event.move.to] || zones[enemy][event.move.from]) continue;
      entered=true;
      int mines=0;
      for (int node=0;node<kNodes;++node)
        mines+=zones[enemy][node] && state.seat_at[node]==enemy && state.rank_at[node]==Mine;
      const int engineers=pos.engineers[side]+pos.engineers[side+2];
      auto& row=seats[actor];
      add(row,"attack_engineers",engineers);
      add(row,"attack_mines",mines);
      add(row,"attack_no_engineer",mines>0 && engineers==0);
      // Denominators for the joint cells are all first entries, added during aggregation.
      add(row,"attack_joint_"+std::to_string(engineers)+"_"+std::to_string(mines),1,0);
      break;
    }
  }

  void round_start(const State& state,const Position& pos,const std::string& round) {
    for (int owner=0;owner<kSeats;++owner) {
      if (pos.engineers[owner]) {
        add(seats[owner],"engineer_death_"+round,0,pos.engineers[owner]);
        add(seats[owner],"engineer_retired_"+round,0,pos.engineers[owner]);
      }
      if (pos.flags[owner]==kNone) continue;
      int friends=0;
      for (int node=0;node<kNodes;++node)
        friends+=zones[owner][node] && node!=pos.flags[owner] && state.seat_at[node]>=0 &&
                 team_of(state.seat_at[node])==team_of(owner);
      add(seats[owner],"guard_"+round,friends);
    }
  }

  std::array<int,kSeats> contacts(const State& state,const StepInfo& event) {
    const auto [from,to]=event.move;
    const int actor=event.seat, attacker=state.id_at[from], target=state.id_at[to];
    const int rank=state.rank_at[from], defender=state.seat_at[to], target_rank=state.rank_at[to];
    expect_value(attacker>=0 && state.seat_at[from]==actor,"PE invalid acting piece");
    auto& row=seats[actor];
    add(row,"turns",1);
    if (pending[actor]!=kNone) {
      add(row,"engineer_next_probe",attacker==pending[actor] && target>=0 &&
                                     unknown_enemy_contact(observe(state,actor),event.move));
      pending[actor]=kNone;
    }
    std::array<int,kSeats> lost{};
    if (event.outcome==Outcome::Move) return lost;
    expect_value(target>=0 && team_of(actor)!=team_of(defender),"PE invalid contact target");
    const bool removed=event.outcome!=Outcome::DefenderWins;
    const bool lost_attacker=event.outcome!=Outcome::AttackerWins;
    if (rank==Engineer && !lost_attacker) pending[actor]=attacker;
    if (rank==Bomb) add(row,"bomb_large",removed && (target_rank==Corps || target_rank==Marshal));
    if (last_contact[target]!=kNone && last_contact[target]!=attacker)
      add(row,"assist_repeat",removed);
    add(row,"assist_removals",removed && last_contact[target]!=kNone && last_contact[target]!=attacker,removed);
    last_contact[target]=attacker;
    if (lost_attacker) {
      add(row,"no_gain_"+std::to_string(rank),!removed);
      lost[actor]+=rank==Engineer;
    }
    if (removed) {
      add(seats[defender],"no_gain_"+std::to_string(target_rank),!lost_attacker);
      lost[defender]+=target_rank==Engineer;
    }
    return lost;
  }

  void measure(const d1::Game& game) {
    Position pos(game.frames.front());
    for (size_t i=0;i<game.events.size();++i) {
      const auto& state=game.frames[i];
      const auto& event=game.events[i];
      expect_value(state.ply==static_cast<int>(i),"PE inconsistent ply");
      const auto round=std::to_string(state.ply/kSeats+1);
      if (state.ply%kSeats==0) round_start(state,pos,round);
      attack(state,pos,event);
      const auto lost=contacts(state,event);
      const Position next(game.frames[i+1]);
      for (int seat=0;seat<kSeats;++seat) {
        const int retired=pos.engineers[seat]-next.engineers[seat]-lost[seat];
        expect_value(retired>=0,"PE engineer inventory mismatch");
        if (lost[seat]) add(seats[seat],"engineer_death_"+round,lost[seat],0);
        if (retired) add(seats[seat],"engineer_retired_"+round,retired,0);
      }
      pos=next;
    }
    for (int seat=0;seat<kSeats;++seat) add(seats[seat],"engineer_next_censored",pending[seat]!=kNone,0);
  }

  void print(int seq,int result,int plies) const {
    std::cout<<'['<<seq<<','<<result<<','<<plies;
    for (const auto& row:seats) {
      const char* comma="";
      std::cout<<",{";
      for (const auto& [name,counts]:row) {
        std::cout<<comma<<'"'<<name<<"\":";
        d1::numbers(counts);
        comma=",";
      }
      std::cout<<'}';
    }
    std::cout<<"]\n";
  }
};

void fixtures(const Rules& rules) {
  auto state=c5::two_flags();
  c5::put(state,2,0,c5::point(2,5,1),Flag);
  c5::put(state,3,0,c5::point(3,5,1),Flag);
  const int from=c5::point(1,3,0), mine=c5::point(1,4,1);
  const int corps=c5::point(1,4,2), bomb=c5::point(1,4,3);
  c5::put(state,0,1,from,Engineer);
  c5::put(state,1,1,mine,Mine);
  c5::put(state,1,2,corps,Corps);
  c5::put(state,2,1,bomb,Bomb);
  Economy model{Position(state)};
  model.round_start(state,Position(state),"1");
  const auto move=[&](int seat,int start,int end) {
    state.to_move=static_cast<int8_t>(seat);
    const Move action{static_cast<uint8_t>(start),static_cast<uint8_t>(end)};
    const auto before=state;
    expect_value(is_legal(state,action),"PE fixture illegal action");
    const auto event=recorded_move(state,action,rules);
    model.attack(before,Position(before),event);
    model.contacts(before,event);
  };
  move(0,from,mine);
  move(0,mine,corps);
  move(2,bomb,corps);
  expect_value(model.seats[0]["engineer_next_probe"]==Counts{1,1} &&
               model.seats[0]["no_gain_3"]==Counts{1,1} &&
               model.seats[0]["attack_joint_1_1"]==Counts{1,0} &&
               model.seats[1]["guard_1"]==Counts{2,1} &&
               model.seats[2]["assist_repeat"]==Counts{1,1} &&
               model.seats[2]["bomb_large"]==Counts{1,1},"PE fixture labels differ");
}
}

int main(int argc,char** argv) {
  if (argc!=4) return 2;
  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);
  try {
    const auto human=d1::load_rules(argv[1],true), dark=d1::load_rules(argv[2]), reveal=d1::load_rules(argv[3]);
    pe::fixtures(dark);
    char source;
    while (std::cin>>source) {
      int seq,result,plies;
      d1::read(seq); d1::read(result); d1::read(plies);
      jq::expect_value((source=='G' || source=='D' || source=='R') && plies>0,"PE invalid header");
      auto rules=source=='G' ? human : source=='R' ? reveal : dark;
      const auto game=source=='G' ? d1::archive(rules,plies,result) : d1::generated(source,rules,plies,result);
      jq::expect_value(game.events.size()==static_cast<size_t>(plies),"PE replay coverage differs");
      pe::Economy measure{pe::Position(game.frames.front())};
      measure.measure(game);
      measure.print(seq,result,plies);
    }
    return std::cin.eof() ? 0 : 1;
  } catch (const std::exception&) {
    std::cerr<<"PE native replay rejected an input or measurement\n";
    return 1;
  }
}
