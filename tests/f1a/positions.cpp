#include "../../sim/archive_review.h"
#include "../../sim/f1_features.h"
#include "../../sim/f1_symmetry.h"
#include "../../sim/selfplay_arena.h"
#include "../../sim/tactical_search.h"
#include <chrono>
#include <cstring>
#include <set>

namespace {
using namespace jq;
using namespace jq::f1;
using Clock=std::chrono::steady_clock;
constexpr int stride=4, ts_piece_limit=12;
constexpr tactical::Limits ts_limits{4,5000};
static_assert(feature_count==89 && feature_schema_hash==0x4be7c0a1fbb579e1ULL);

int pieces(const State& state) {
  return static_cast<int>(std::count(std::begin(state.alive),std::end(state.alive),true));
}

struct Dataset {
  std::ofstream file;
  uint32_t rows=0, roots=0, ts_attempted=0, ts_proved=0, ts_exhausted=0, truncated=0;
  Clock::duration ts_time{};
  std::set<uint32_t> families;
  std::set<uint64_t> rule_hashes;

  explicit Dataset(const char* path) : file(path,std::ios::binary) {
    expect_value(bool(file),"sample file could not be created");
    file.write("JQVS0001",8);
    put(feature_count,4);
    put(feature_schema_hash,8);
    put(0,4);
  }

  void put(uint64_t value,int bytes) {
    for (int i=0;i<bytes;++i) file.put(static_cast<char>((value>>(8*i))&0xff));
  }

  void put_float(float value) {
    static_assert(sizeof(float)==4 && std::numeric_limits<float>::is_iec559);
    uint32_t bits;
    std::memcpy(&bits,&value,sizeof bits);
    put(bits,4);
  }

  void game(const std::vector<State>& positions,const Rules& rules,Result result,
            int plies,uint32_t family,int source) {
    expect_value(result!=Result::Ongoing && !positions.empty(),"sample game is incomplete");
    families.insert(family);
    rule_hashes.insert(rules_hash(rules));
    const float score=result==Result::Team0Wins ? 1.0f : result==Result::Team1Wins ? 0.0f : 0.5f;
    for (const auto& state:positions) {
      const int count=pieces(state), remaining=result==Result::Truncated ? -1 : plies-state.ply;
      expect_value(state.ply>=0 && state.ply<plies && state.ply<=UINT16_MAX &&
                   remaining<=INT16_MAX,"sample ply outside format");
      ++roots;
      truncated+=remaining==-1;
      int proof=0;
      if (count<=ts_piece_limit) {
        ++ts_attempted;
        const auto start=Clock::now();
        const auto analysis=tactical::analyze(state,rules,ts_limits);
        ts_time+=Clock::now()-start;
        ts_exhausted+=analysis.budget_exhausted;
        if (!analysis.budget_exhausted) proof=analysis.value;
        ts_proved+=proof!=0;
      }
      for (int rotation:{0,2}) {
        const auto root=rotation ? rotated_state(state,rotation) : state;
        for (float value:features(root,rules)) put_float(value);
        put_float(score);
        put(static_cast<uint16_t>(remaining),2);
        put(static_cast<uint8_t>(proof),1);
        put(count/5,1);
        put(family,4);
        put(source,1);
        put(root.to_move,1);
        put(root.ply,2);
        ++rows;
      }
    }
    expect_value(bool(file),"sample write failed");
  }

  void finish(size_t games,uint64_t observation_hash=0,uint64_t prior_hash=0) {
    file.seekp(20);
    put(rows,4);
    file.close();
    expect_value(bool(file),"sample finalize failed");
    std::cout<<"{\"games\":"<<games<<",\"rows\":"<<rows<<",\"roots\":"<<roots
             <<",\"families\":"<<families.size()<<",\"truncated_roots\":"<<truncated
             <<",\"ts_attempted\":"<<ts_attempted<<",\"ts_proved\":"<<ts_proved
             <<",\"ts_exhausted\":"<<ts_exhausted
             <<",\"ts_seconds\":"<<std::chrono::duration<double>(ts_time).count()
             <<",\"schema_hash\":\""<<feature_schema_hash<<"\",\"feature_count\":"<<feature_count
             <<",\"observation_hash\":\""<<observation_hash<<"\",\"prior_hash\":\""<<prior_hash
             <<"\",\"rule_hashes\":[";
    bool first=true;
    for (uint64_t hash:rule_hashes) {
      if (!first) std::cout<<',';
      std::cout<<'"'<<hash<<'"';
      first=false;
    }
    std::cout<<"]}\n";
  }
};

void human(const char* path,const char* profile) {
  Rules base;
  std::string error;
  expect_value(parse_rules(read_text(profile),base,error),"invalid archive sample rules");
  Dataset dataset(path);
  uint32_t family;
  size_t games=0;
  while (std::cin>>family) {
    int first,ccw,reveal,result,plies;
    std::string tape;
    expect_value(bool(std::cin>>first>>ccw>>reveal>>result>>plies>>tape),"invalid archive sample request");
    auto rules=base;
    rules.ccw=ccw!=0;
    rules.marshal_reveals_flag=reveal==1;
    const ArchiveRows rows(decode_archive_tape(tape));
    expect_value(archive_first_seat(rows)==first,"archive sample opening differs");
    ArchiveReview review;
    review.render_frames=false;
    init_state(review.state,rows.layouts,first,rules);
    std::vector<State> positions;
    for (int i=0;i<rows.entries;++i) {
      const auto row=rows.row(i);
      if (rows.byte(row)==95) {
        if (review.state.ply%stride==0) positions.push_back(review.state);
        review.play(rows,row,i+1,rules);
      } else {
        expect_value(rows.byte(row)==245,"archive sample control differs");
        review.control(rows,row,i+1,rules);
      }
    }
    expect_value(review.ended && review.captured_flag==kNone && int(review.state.result)==result &&
                 review.state.ply==plies,"archive sample ending differs");
    dataset.game(positions,rules,review.state.result,plies,family,0);
    ++games;
  }
  expect_value(std::cin.eof() && games>0,"invalid archive sample batch");
  dataset.finish(games);
}

void selfplay(int argc,char** argv) {
  expect_value(argc>=12,"missing full-visibility arena arguments");
  const auto cfg=arena_arguments(argc-1,argv+1);
  bool explicit_prior=false;
  for (int i=11;i+1<argc;i+=2) explicit_prior |= std::string_view(argv[i])=="--prior";
  expect_value(cfg.visibility==IdentityVisibility::AllIdentities && explicit_prior &&
               !cfg.candidate && cfg.openings.empty() && cfg.samples.empty() && cfg.threads==1,
               "position sampler requires full visibility, generated layouts, one thread and an explicit prior");
  constexpr uint64_t family_base=0x80000000ULL, block_size=4;
  expect_value((cfg.first_seed+cfg.games-1)/block_size<family_base,"seed block outside family range");
  Dataset dataset(argv[1]);
  std::vector<State> positions;
  for (size_t i=0;i<cfg.games;++i) {
    positions.clear();
    const auto summary=parse_json(arena_game(cfg,i,&positions));
    size_t sampled=0;
    for (size_t j=0;j<positions.size();j+=stride) positions[sampled++]=positions[j];
    positions.resize(sampled);
    const auto family=static_cast<uint32_t>(family_base+(cfg.first_seed+i)/block_size);
    dataset.game(positions,cfg.rules,static_cast<Result>(summary.at("result").integer()),
                 summary.at("plies").integer(),family,1);
  }
  dataset.finish(cfg.games,cfg.observation_hash,cfg.prior_hash);
}

int move_key(Move move) { return move.from*kNodes+move.to; }

void topology_rotation(int turns) {
  std::set<int> nodes;
  const auto& board=Board::get();
  const auto rotate=[turns](int node) { return rotated_node(node,turns); };
  for (int n=0;n<kNodes;++n) {
    const int m=rotate(n);
    expect_value(m>=0 && nodes.insert(m).second,"node permutation differs");
    const auto& from=board.node(n);
    const auto& to=board.node(m);
    expect_value(to.kind==from.kind && to.rail==from.rail &&
                 to.seat==(from.seat==kNone ? kNone : (from.seat+turns)%kSeats),"rotated node differs");
    const auto check_edges=[&](const auto& source,const auto& target) {
      std::set<int> mapped;
      for (int edge:source) mapped.insert(rotate(edge));
      expect_value(mapped==std::set<int>(target.begin(),target.end()),"rotated edges differ");
    };
    check_edges(board.road(n),board.road(m));
    check_edges(board.rail_adj(n),board.rail_adj(m));
  }
  for (int i=0;i<board.line_count();++i) {
    std::vector<uint8_t> mapped;
    for (int node:board.line(i)) mapped.push_back(static_cast<uint8_t>(rotate(node)));
    auto reverse=mapped;
    std::reverse(reverse.begin(),reverse.end());
    bool found=false;
    for (int j=0;j<board.line_count();++j) found |= board.line(j)==mapped || board.line(j)==reverse;
    expect_value(found,"rotated straight railway differs");
  }
}

void symmetry(const Rules& rules,int turns) {
  topology_rotation(turns);
  const auto rotate=[turns](int node) { return rotated_node(node,turns); };
  SelfplayArena cfg;
  cfg.rules=rules;
  int plies=0, collisions=0;
  for (uint64_t seed:{42,43,44,45}) {
    auto state=arena_start(cfg,seed,0);
    auto rotated=rotated_state(state,turns);
    Rng rng(seed);
    const auto before=features(state,rules), repeat=features(state,rules);
    expect_value(std::memcmp(before.data(),repeat.data(),sizeof before)==0,"feature bytes differ");
    for (int i=0;i<2*RankCount;++i)
      expect_value(before[i]==2*kRankCount[i%RankCount],"opening material feature differs");
    while (state.result==Result::Ongoing) {
      std::vector<Move> moves, rotated_moves;
      legal_moves(state,moves);
      legal_moves(rotated,rotated_moves);
      std::set<int> expected, actual;
      for (auto move:moves)
        expected.insert(rotate(move.from)*kNodes+rotate(move.to));
      for (auto move:rotated_moves) actual.insert(move_key(move));
      expect_value(expected==actual && moves.size()==rotated_moves.size(),"rotated legal moves differ");
      const auto move=moves[rng.below(static_cast<uint32_t>(moves.size()))];
      const Move mapped{static_cast<uint8_t>(rotate(move.from)),static_cast<uint8_t>(rotate(move.to))};
      const auto a=step(state,move,rules), b=step(rotated,mapped,rules);
      const auto mask=[turns](unsigned bits) {
        return ((bits<<turns)|(bits>>(kSeats-turns)))&15u;
      };
      const auto target=rotated_state(state,turns);
      expect_value(state_hash(rotated)==state_hash(target) && a.outcome==b.outcome &&
                   a.seat==(b.seat+kSeats-turns)%kSeats &&
                   a.end_reason==b.end_reason && mask(a.eliminated_mask)==b.eliminated_mask &&
                   mask(a.revealed_mask)==b.revealed_mask && mask(a.skipped_mask)==b.skipped_mask,
                   "rotated transition differs");
      for (int seat=0;seat<kSeats;++seat)
        expect_value(a.exit_reason[seat]==b.exit_reason[(seat+turns)%kSeats],"rotated exit reason differs");
      collisions+=a.outcome!=Outcome::Move;
      ++plies;
    }
  }
  expect_value(collisions>0,"rotation fixture needs collisions");
  std::cout<<"PASS rotation="<<turns<<" games=4 plies="<<plies<<" collisions="<<collisions<<'\n';
}

void fixtures(const char* output,const char* profile) {
  Rules rules;
  std::string error;
  expect_value(parse_rules(read_text(profile),rules,error),"invalid fixture rules");
  symmetry(rules,1);
  symmetry(rules,2);
  rules.ccw=!rules.ccw;
  rules.marshal_reveals_flag=!rules.marshal_reveals_flag;
  symmetry(rules,1);
  symmetry(rules,2);
  SelfplayArena cfg;
  cfg.rules=rules;
  const auto state=arena_start(cfg,42,0);
  auto won=state;
  won.result=Result::Team0Wins;
  expect_value(rotated_state(won,1).result==Result::Team1Wins &&
               rotated_state(won,2).result==Result::Team0Wins,"rotated winning team differs");
  Dataset dataset(output);
  dataset.game({state},rules,Result::Team0Wins,1,19,1);
  dataset.game({state},rules,Result::Truncated,1,20,1);
  dataset.finish(2);
}
}  // namespace

int main(int argc,char** argv) {
  try {
    expect_value(argc>=3,"usage: f1a_positions OUTPUT human|fixtures RULES or OUTPUT selfplay-arena ...");
    const std::string mode=argv[2];
    if (mode=="human" && argc==4) human(argv[1],argv[3]);
    else if (mode=="fixtures" && argc==4) fixtures(argv[1],argv[3]);
    else if (mode=="selfplay-arena") selfplay(argc,argv);
    else throw std::runtime_error("invalid positions sampler command");
    return 0;
  } catch (const std::exception&) {
    // Some inputs are private. Native exception text is deliberately suppressed.
    std::cerr<<"F1a sample or fixture validation failed\n";
    return 1;
  }
}
