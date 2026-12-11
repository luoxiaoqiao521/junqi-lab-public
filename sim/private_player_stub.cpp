#include "private_player.h"

namespace jq {
bool has_private_player() { return false; }
std::unique_ptr<PrivateSession> make_private_session(const PrivateSessionInit&) { return {}; }
}  // namespace jq
