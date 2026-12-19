// P0b: dump our board topology (road and rail adjacency) as JSON for the DeepJunqi mapping check.
#include <cstdio>
#include "../../core/board.h"
int main() {
  const auto& b = jq::Board::get();
  std::printf("{\"road\":[");
  bool first = true;
  for (int n = 0; n < jq::kNodes; ++n) for (int m : b.road(n)) if (n < m) { std::printf("%s[%d,%d]", first ? "" : ",", n, m); first = false; }
  std::printf("],\"rail\":[");
  first = true;
  for (int n = 0; n < jq::kNodes; ++n) for (int m : b.rail_adj(n)) if (n < m) { std::printf("%s[%d,%d]", first ? "" : ",", n, m); first = false; }
  std::printf("],\"hq\":[");
  first = true;
  for (int n = 0; n < jq::kNodes; ++n) if (b.node(n).kind == jq::NodeKind::HQ) { std::printf("%s%d", first ? "" : ",", n); first = false; }
  std::printf("],\"camp\":[");
  first = true;
  for (int n = 0; n < jq::kNodes; ++n) if (b.node(n).kind == jq::NodeKind::Camp) { std::printf("%s%d", first ? "" : ",", n); first = false; }
  std::printf("]}\n");
}
