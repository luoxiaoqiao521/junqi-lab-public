结论 通过。按用户授权改写公开仓 `main`，远端复核指向 `e2cedc323574d736990db9bf5bff08f86682a5a8`，只有 1 个提交，父提交数为 0。
做了什么 发布此前验收的暂存快照 `f3b1732`，源基线 `ff12bdf`，保留 3 个算法测试路径，排除 10 个书籍相关路径。公开仓推送前的 `14f99d9` 独有路径与这 10 个排除项一致。本机 `main` 已前进到 `f30f783`，本次使用票书指定的原暂存快照。
门槛 合成导出测试 2 项通过，快速门禁通过。暂存与新公开提交单独扫描均为 `PUBLISH CHECK PASS`，每次扫描 1,182 个对象，排除路径存在数为 0。原历史 `d48ad0b` 的扫描失败，共命中 3 次，其中 `tools/measure_deadline_opening.py` 命中 1 次。改写前后远端均只有 `HEAD` 和 `refs/heads/main`。
产物 `D:/junqi-lab-publish-staging`、`D:/junqi-lab-public-clone`。完整门禁 `build/publish-update/check.log`，扫描 `build/publish-update/stage.log`、`build/publish-update/public-before.log`、`build/publish-update/orphan-scan.log`，远端复核 `build/publish-update/rewrite-push.log`。
未确认 GitHub 可能仍按旧哈希短期提供 `d48ad0b`，已有克隆／分叉保留旧历史。
关键数 发布 1,148 个文件，8 个文件替换 18 处，17 个占位名，13,108 个禁词。快速门禁 104.042 秒，吞吐与峰值内存未测。
排除 `docs/REPORTS/book-identity-priors.md`、`docs/REPORTS/book-to-junqi-training.md`、`docs/REPORTS/tutorial-rules-and-tests.md`、`docs/REPORTS/tutorial-techniques.md`、`docs/REPORTS/tutorial-techniques.status.json`。
排除 `ops/BOOK_TACTICS_QUEUE.md`、`ops/tasks/ts-tutorial-techniques.json`、`tools/tutorial_extract.py`、`tools/tutorial_ocr.ps1`、`tools/tutorial_raster.py`。
待决问题 无。
