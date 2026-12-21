# P0 US05 维护小组与目录纠错

- 关联任务：#5 #9 #39 #46 #56
- 用户任务：学生自愿核价，选择是否共享进度。组员看到同一校区的动态，不能读取对方证据或自行审核。本人可撤回待审申请，采纳后公共价更新，原消费金额不变。
- 保留与风险：保留无组提交和原供给编号。成员与审核权限分离。未核实的配料与过期价格不能沿用。组员不可读取原始证据、审核意见或已读状态。
- 工程证据：us05-groups-01-red.log 记录 7 个缺路由反例，04-read-red 检出个人已读时间混入审核正文，07-conflict-red 检出缺少冻结价格。改用独立已读表，审核时固定冲突快照。us05-groups-09-suite.log 记录 python -m unittest discover -s server -v 的 216 项通过，含 12 项小组测试。详见[服务契约](../delivery/group-api.md)。
- 前后对照：原先只有独立申请。现在关联需要本人选择，撤回不改目录。原价 12 元、申请 13 元、另一人先改到 14 元后，后续再改到 15 元也不会改写原冲突。未关联的相同业务复测一致。
- 设计与实装：沿用我的页面小字号列表，提供独立入口。隔离包 b022b99a4c680a0138d4fb70e40914bd4306a29e7488e3c5effc51779f782853，group01/screens/group-create-owned.png 与 group-join-confirmation.png 显示成员数与加入确认。group-correct-1-pending.png 本人看到原价与申请价，group-peer-pending.png 同伴只看到最少进度。撤回确认图顶部仍有个人撤销入口，需修正后复验。
- 图片与演示：双台临时模拟器均为 1440×3200、560 dpi、字号 1.0，使用合成午餐及临时 HTTPS。小组页面不显示照片或私人资料。授权图与撤图另见 development-recovery.md。
- 推荐与反馈：服务专项核对同一版本下的推荐、详情和比价，未审核的申请不改菜单，原账仍为 1200 分。固定双机 10 元样例另存。
- 留存风险：双机端到端、断流、重试、并发和后续正式复验分别记证。本批不计入正式轮次，现场核价另记。
- 工程结论：通过
- 体验结论：需改进
- 真人试点：未验证
- 正式上线：未验证

## Android 与隔离回归

- groups-red.log 的入口和受限链接失败，groups-green.log 修正。group-undo-red.log 复现小组中显示个人撤销，conflict-ui-red.log 缺冲突时的金额。group-undo-green.log 的 Android 71 项与 Lint 通过。加入小组链接后原 21 个受限链接均保留，增加到 22 个。小组与审核页只显示本页刷新。
- group01 两台手机建立午餐核价组，成员取消后再加入。关联申请后撤回，再次提交后由第三人采纳。group-ack-unread.png 至 group-ack-read.png、group-peer-leave-left.png、group-owner-leave-retained.png 可查读回。公共价 1100 分，目录版本 9。最后在 group-prices-001.mp4 第 5 秒看到减少重复的解释，刚吃过的菜排到前三以外，测试找不到菜。复验改用第二账号验证默认推荐，原账号还要验证近期降权、本餐预算与 10 元原票，暂不签收。
- 659042208111a3aea9a52a0846606f3be38f187aa5988d3cc40567f3af42a370 的 change01/tests/change-recovery.json 首案，两次双击各只发一个 POST，损坏回执后原号查回。版本由 8 到 9，原票 10 元，比较 11 与 12 元差 1 元。见 accepted-review-outcome.png、accepted-peer-compare.png、accepted-student-original-receipt.png。未送达后查无记录，rejected-submit-retained.png 可见原输入与重新提交提示。其余结果另记。
- 交接表 76 项，服务专项 29 项，Web 模拟和跨端全部未测。tools/test_web_contract_table.py 13 项、tools/test_group_journey.py 3 项、tools/test_change_recovery_journey.py 7 项通过。

## 开发包双机复测

同一隔离包 659042208111a3aea9a52a0846606f3be38f187aa5988d3cc40567f3af42a370，临时 HTTPS 服务与固定业务日。原始图、录像仅留本地。两次录制均完成，正式分级轮次尚未开始。

| 证据 | 实测 |
| --- | --- |
| group02/tests/group.json，35 张 PNG 和 13 段录像 | 建组及确认加入，可撤回再交。非本人的小组动态无证据、编号和撤回权限。标为已读仅更新本人。退组后他人不再可见，作者仍能查本人的申请。归零后可以重入。 |
| group-create-owned.png、group-prices-new-price.png、group-prices-original-receipt.png | 已去掉公共申请页面的私人撤销。未记餐者默认前三，原账号本餐上限 12 元筛出两道，两端目标菜同为 1100 分、版本 9。旧账 1000 分。 |
| change01/tests/change-recovery.json，43 张 PNG 和 18 段录像 | 原价 10 元版本 8。采纳后 11 元版本 9。未送达重查 404 后按原编号重投，驳回仍 10 元版本 8。并发先改至 14 元后旧申请冲突，版本仍为 9。三案跨端校验推荐、详情、比价、原账。 |
| rejected-student-outcome.png、conflict-review-outcome.png | 驳回显示处理理由。冲突虽为 HTTP 200，屏幕显示原 10 元、申请 11 元、冲突时 14 元，明确未采纳。 |

[审核回执](https://github.com/caizifeng06-lab/campus-bites-android/issues/5#issuecomment-7922290500) · [小组复验](https://github.com/caizifeng06-lab/campus-bites-android/issues/5#issuecomment-7922399673)
