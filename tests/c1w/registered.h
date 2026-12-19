#pragma once
// C1w registered leaf term (prereg rule; numbers from build/c1w/gate.json and export.json).
// Form S selected (OOF gain vs v1 1.812% > form O 1.688%); lambda_cal 20.7988 -> k = 0.5 x 20.7988 = 10.40.
// Model data/derived/hv2/c1w-s1.model sha256 9687657e0762fbb802eaf119f16ffc0ab71a2f996f029b7dbd257236f8eee313.
#include <cstdint>
namespace reg {
inline constexpr const char* kModel="c1w-s1";
inline constexpr char kForm='S';
inline constexpr double kA=0.023150687873443876;  // unused by form S
inline constexpr double kB=0.43523445704311275;
inline constexpr int kKCenti=1040;
inline constexpr uint64_t kFingerprint=11044943392237722286ull;
} // namespace reg
