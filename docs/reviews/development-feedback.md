# P0 US04 自愿反馈与回执复核

- 关联任务：#4 #8 #9 #5 #45 #55
- 用户任务：可以只写一餐，也能主动查看反馈对推荐的影响。个人避雷、少油和公共售罄需明确区分。回执不能误指同名新餐。
- 保留与风险：保留手填核对。试算后未保存不得改原账。用户后设的独立档案与明确忌口不能被建议替换。撤图后旧回执不能恢复旧图片。
- 工程证据：voluntary-red.log 两项失败，suggestion-red.log 缺主动确认入口，修复后 suggestion-green.log 构建与 Lint 通过。us04-feedback-01-red.log 五个服务端反例，test_feedback_scope.py 八项和 voluntary-server.log 全量 190 项通过。补齐试算基准与逐餐版本后 receipt-media-green2.log 中 Android 60 项和 Lint 通过。
- 前后对照：旧反馈表点预览就会试算，且只改原因时原少油会被遗漏。现有保存、主动试算和本地核对三个操作。试算按原餐合并变更，确认建议绑定同一校区策略和本人原餐集合，支持只撤回作用。
- 设计与实装：与 02 已选和记录页面对照。feedback01/screens/record-restart-record-local-preview.png 只显示待保存内容。record-revoke-record-source.png 的调整和整条反馈分别可撤回。选择后的成功提示仍需在窄屏复核。开发 APK 为 f72d9566483c80e87a75dadf4ee8583a67fb6d19a7124785dffa5de0e575ecfb，早于逐餐媒体版本补丁。
- 图片与演示：隔离 API 35 主屏、固定合成菜单、两个独立账号。receipt-media-red.log 发现账本与配置之间撤图时未校验个人响应和逐餐版本。新增混排与占位检查，授权图片另跑投稿与撤图实装。原始图像与视频不随仓库分发。
- 推荐与反馈：在 12 元、清淡、避花生条件下，喜欢、太油、以后少油，同菜单仍首推番茄滑蛋饭。结束后继续避开为香菇滑鸡饭，仅本餐避开为菌菇汤面。见 feedback01/screens/record-preview-record-keep.png 和 record-preview-record-release.png。反复切换时云端原账不变。
- 留存风险：暂不签收。换菜避雷、账号过期、供给型餐账图片、重复反馈和多设备依赖累计实装。
- 工程结论：未验证
- 体验结论：需改进
- 真人试点：未验证
- 正式上线：未验证

## 回执与选餐相邻路径

1. f414f74 干净构建运行 choice02。PREF 的 23 处界面与 28 次选择结果完成，含长期避鸡蛋与本餐避花生。SWAP 录像 swap-1-001.mp4 第 33 秒显示主动避雷后误报公共菜品变化。intentional-block-red.log 复现，区分主动避雷后 intentional-block-green.log 通过，仍须重跑设备组。
2. 使用 tools/late_receipt_journey.py。late01/tests/late-receipts.json、15 张 PNG 分别核对迟到、过旧、已删、售罄、精确到期。原餐 10 元与后加同名 7.70 元独立，旧回执无撤销，删除不复活。旧版个人快照只显示未确认，按原号复查。售罄与精确到期均未写账，原按钮消失。证据为 late-receipt-stale-stale-snapshot.png、late-receipt-deleted-other-row-only.png 及两张 unavailable.png。
3. 反馈试算拒绝非整数个人版本，trial-base-red.log 留存反例。媒体首轮测试曾把 Kotlin 列表传给 JSONObject.put，导致测试对象并非 JSON 数组，保留原失败且补查数组长度与非法结构。

## D10 追加实装

- feedback01/tests/feedback.json 的 RECORD-01 至 08 跑完，101 次点击、6 次滑动，包含四次主动试算。SUGGEST 第一次在撤销后查找本餐条件中断。最后一帧仍在最近一餐的账单，符合不自动推下一餐的要求。
- 开发包 5ee9b5e2a7b7344720b152792f8dc958a70eb589ce860049b9aa6fd0f397cc52 运行 feedback02 单项。三次太油只记录，取消零写，确认仅一次，撤销一次，还原原餐和建议，另一个账号不变。24 次点击，见 suggest-decision-undone-receipt.png 和 suggest-restored-pending-again.png。恢复推荐必须主动点继续选餐。
- 同一开发包的 choice03 单项跑完 SWAP，82 次点击、8 次滑动。核对 swap-1-SWAP-09-blocked.png 顶部准确提示已避雷，未自动选中替代菜。核对 swap-1-SWAP-05-meal-trial.png 和 swap-2-SWAP-05-record-reopen.png，重登仍为 14 元香菇滑鸡饭。分组诊断不能合算成完整轮次。
- 空校区使用首校区策略。media-default-red.log 复现未建档用户配置检查遗漏，media-default-green.log 的 Android 61 项、Lint 与构建通过。原有图片测试仅调整注解顺序，断言不变。独立设备防误用测试 8 项、反馈工具 4 项和图片账单工具 3 项通过。仍须复验旧版 PAIR、完整套件和双机撤图。
