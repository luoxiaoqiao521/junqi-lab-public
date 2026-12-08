# 接手回执：P1-01 编译恢复与局部回归

## 本轮范围与接手证据
- 分支：codex/takeover-p1-01。保留 Claude 已有文档、配置及八份核心文件；未清理、重置或提交其未提交修改。
- 本轮允许修改 core/、tests/、tools/、docs/REPORTS/、docs/decisions.md；未修改原始数据、第三方目录、中台或系统配置。
- 用户提供三个 Claude 导出链接各尝试一次，均返回 HTTP 403，未取得导出内容。因此依据本地文件接手，不能声称已读到仅存在于导出对话中的修订。
- 本轮边界：补缺失布局模块、修复碰撞存活状态、建立局部编译与测试入口。不自动领取下一轮任务。

## 改动
- layout.h/cpp：内部槽位映射、布局生成及校验。实验限制为旗在大本营、雷在后两排、炸弹不在首排；与外部 jql 编码无关。
- state.cpp：place_piece 恢复 alive，修复攻击方吃子成功后棋盘有子而存活标志为假的矛盾。
- rng.h：补自身需要的 cstddef 头文件。
- tests/core_smoke.cpp、tools/check_core.ps1：使用已有 MSVC，在子进程初始化环境，静态运行库，编译警告视为错误。
- 删除：移除普通移动路径中重复的 alive 赋值；未删除用户文件。

## 验收
|项|结果|
|---|---|
|全部现有核心文件编译 /W4 /WX|通过|
|10000 个种子生成布局合法、同种子复现、非法布局拒绝|通过|
|129点坐标往返、道路对称、行营/大本营/中心数量|通过（内部结构检查）|
|合法吃子后攻击方存活、守方移除、位置一致|通过|
|独立拓扑、真实棋谱与 GwanKei 差分|未验证|
|全部规则分支、走子撤销、配置解析异常输入|未验证|
|Observation 信息隔离、四座位自动对局、日志重放|未验证|
|完整工程 check、黄金日志、发布包检查、独立审查|未验证|

## 检查命令及完整输出
在 D:\junqi-lab 运行 `powershell -NoProfile -File tools/check_core.ps1`。

```text
board.cpp
rules.cpp
state.cpp
layout.cpp
core_smoke.cpp
正在生成代码...
PASS layouts: 10000 seeds; topology invariants; collision survivor
Build and test elapsed_seconds=4.9230913
Test executable bytes=255488
NOT VERIFIED: QQ compatibility, GwanKei diff, Observation isolation, replay golden logs, full engineering check, release size, peak memory.
```

这是构建加测试耗时，不是对局吞吐。峰值内存、节点/秒、局/秒未测。测试程序体积不是发布安装体积。

## 未确认项与下一入口
- 布局生成有分布偏差，只服务规则测试，不能用于推断先验的正确性论证。
- 现有规则解析器是简化字符串解析，异常数值与结构错误的严格拒绝尚需单独测试修复。
- State 和模板走法生成仍在同一头文件；后续接 Observation 前需拆分，避免玩家侧包含真实状态类型。
- P1-01 尚缺独立移动案例、边界拒绝、走子撤销恢复；先补这些，再进入 P1-02/03，不把本轮冒烟当阶段验收。
- QQ 未确认规则仍按配置实验取值执行，不宣称兼容。
- 无需新增依赖或权限。本轮未完成完整工程 check，状态 machine_complete=false；Claude 独立审查待恢复后另安排。
