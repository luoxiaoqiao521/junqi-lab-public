#define NOMINMAX
#include "fixtures.h"
#include <windows.h>
#include <fcntl.h>
#include <io.h>

namespace hg1 {
static Trace read_game(char tag,std::istream& input,const Profile& profile) {
  Trace failed;
  if(tag=='G') {
    std::string hex;
    expect_value(bool(input>>hex),"missing tape");
    std::optional<ArchiveRows> raw;
    try {
      raw.emplace(decode_archive_tape(hex));
      archive_first_seat(*raw);
    } catch(const std::runtime_error&) {
      failed.reject(raw?"first_seat":"deployment");
      return failed;
    }
    return qq(*raw,profile);
  }
  expect_value(tag=='H',"unsupported source");
  Layouts layouts{};
  std::vector<QhEvent> events;
  if(!read_qh(layouts,events,input)) {
    failed.reject("deployment");
    return failed;
  }
  return qh(layouts,events,profile);
}

static int serve(const Profile& profile) {
  // Never display a position or a per-game status on the console or in a log.
  for(auto file:{stdin,stdout})
    if(GetFileType(reinterpret_cast<HANDLE>(_get_osfhandle(_fileno(file))))!=FILE_TYPE_PIPE) return 3;
  if(_setmode(_fileno(stdout),_O_BINARY)==-1) return 4;
  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);
  std::string line;
  while(std::getline(std::cin,line)) {
    std::istringstream input(line);
    char tag;
    int seq;
    if(!(input>>tag>>seq)) return 5;
    const auto trace=read_game(tag,input,profile);
    if(!trace.ok() && (!trace.rows.empty() || trace.issue.empty())) return 6;
    std::cout<<seq<<' '<<(trace.ok()?"legal":trace.issue)<<' '<<trace.archive_end<<' '
             <<trace.rows.size()/row_size<<'\n'<<trace.rows;
    if(!std::cout) return 7;
  }
  return std::cin.eof()?0:8;
}
}

int main(int argc,char** argv) {
  try {
    if(argc!=2) return 2;
    const hg1::Profile profile;
    if(std::string_view(argv[1])=="--pipe") return hg1::serve(profile);
    if(std::string_view(argv[1])!="--fixtures") return 2;
    hg1::fixtures(profile);
    std::cout<<"PASS synthetic replay, terminal rejection and four-viewer isolation, rules="
             <<jq::rules_hash(profile.rules)<<'\n';
    return 0;
  } catch(const std::exception&) {
    std::cerr<<"HG1 native validation failed\n";
    return 1;
  }
}
