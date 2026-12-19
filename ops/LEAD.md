# 主干租约

同一时刻只有一个主控会话（主干）可以提交 main、派工、给工人发消息、合并。会话重启或分叉后，先读本文件与 `muyu orchestration worker-list`，并用 ListAgents 查看是否有其他会话在跑；不是主干就只读，有疑问先问另一会话或用户。

- 当前主干：会话 junqi-lab-59 [bb693f]（2026-12-19 08:20Z 起；junqi-lab-83、junqi-lab-b9 已结束）：main、CPU 与 GPU。
- 分叉会话（2026-12-16）：f5ce4f（B8 规则证据、B7-0；D:/junqi-lab-b8）、03da54（RQ4；D:/junqi-lab-rq4）。分叉收到的用户裁定须当回合转主干，主干当回合写入 docs/decisions.md。
- 交接方式：主干把未完成的派工、待合并分支与待决事项写进交接消息，对方确认后更新本行。
