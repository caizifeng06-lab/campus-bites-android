# 食间 0.6.0 开发与复验证据

[独立审计后整改与双端启动](../reviews/Audit-delivery.md) · [128 项复核范围](../reviews/Audit-scope.csv) · [逐场景设备证据](../reviews/Audit-devices.csv)。下方保留原分级验收历史。

[当前验收进度](https://github.com/caizifeng06-lab/campus-bites-android/issues/56#issuecomment-7923550075) · [GitHub 里程碑](https://github.com/caizifeng06-lab/campus-bites-android/milestones) · [P0 定向复验](../reviews/P0-targeted.md)

P0 已记录 2 轮 · P1 已记录 0 轮 · P2 已记录 0 轮 · P1 整体验证通过（单列）。只统计已有结论的轮次，含未通过的轮次。进行中的实测见上方进度记录。

这里记录分支开发进展。已实现、单测通过、真机或模拟器实测和正式验收分别记录。历史 0.5.0 的结果只作对照。各批次所列提交为功能修订，实测包摘要以对应复核记录为准。

[逐项索引与执行命令](trace.md) · [128 项条件](trace.csv) · [课程验收表](../course/forms/逐项验收.csv) · [轮次](../course/forms/分级迭代.csv) · [隔离演示](demo.md) · [试点与演练](field.md) · [接口变更](api.md) · [供给与配料](supply-contract.md) · [推荐重放](rank-replay.md) · [记餐回执](receipt-api.md) · [反馈](feedback-api.md) · [会话恢复](account-recovery.md) · [维护小组](group-api.md) · [店铺和菜品评价](reviews-api.md) · [跨端交接](web-api.md) · [逐项接口验收](web-api.csv) · [课程稿同步](课程稿同步.md)

实地核价与真人部分保留 FIELD_PENDING。暂缓的外部调用保留 DEFERRED_EXTERNAL。生产未发布，管理网页由独立协作者开发。

[P1 整体验证](../reviews/P1-integration.md) · [32 项验收](../reviews/P1-acceptance.csv) · [实测摘要](../reviews/P1-evidence.csv) · [P1 服务接口](P1-api.md)

## D22　P1 整体验证与跨端改价

2026-12-22 · 6239d47 · US31 · [#42](https://github.com/caizifeng06-lab/campus-bites-android/issues/42)、[#41](https://github.com/caizifeng06-lab/campus-bites-android/issues/41)、[#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45)、[#58](https://github.com/caizifeng06-lab/campus-bites-android/issues/58)

手机和网页共用隔离库。服务按校区限制权限，保留审批与审计。修复同图举报人跨申请自审和同名窗口迁移冲突。

P1 共 8 条故事、32 项条件。完整构建与静态检查通过。Android 222 项、服务 338 项、工具 393 项通过。实装 11 条流程通过。

先按 10 元记餐，手机提价，网页异人审核后待办归零。手机重查显示已采纳，目录 11 元，原记录仍是 10 元。

网页只联调同笔改价。其他管理页由协作者负责。未计入正式分级轮次，未上线。

[详细记录与证据位置](../../docs/reviews/P1-integration.md)

## D21　每日菜单、共同食堂和热度

2026-12-22 · 6239d47 · US15、US19、US16 · [#15](https://github.com/caizifeng06-lab/campus-bites-android/issues/15)、[#19](https://github.com/caizifeng06-lab/campus-bites-android/issues/19)、[#16](https://github.com/caizifeng06-lab/campus-bites-android/issues/16)

生成每日菜单后独立保存与复核。一起吃按共同可选地点提议，双方确认。浏览与吃过分开授权，低样本隐藏数字。

同一设备复跑生成、保存、开餐复核。第二账号通过服务加入房间。分别打开、撤回两项热度授权。

菜单流程从 16 次滑动降至 0 次。一食堂由两人分别确认。人数不足 5 时只提示样本不足，撤回后恢复授权入口。

第二人使用独立会话。尚无两部实体机现场试点。热度不表示现场人数或排队时长。

[详细记录与证据位置](../../docs/reviews/P1-integration.md)

## D20　口味报表与私密清单

2026-12-22 · 6239d47 · US13、US14 · [#13](https://github.com/caizifeng06-lab/campus-bites-android/issues/13)、[#14](https://github.com/caizifeng06-lab/campus-bites-android/issues/14)

区分下单、确认吃过和明确喜欢，支持纠正和撤销。清单默认私密，公开前可核对条目与备注，接收人可独立复制。

在临时设备先记餐，再手录并删除订单。用第二个授权会话复制清单，作者撤回后重试原分享码。

订单从 0 到 1 再归零，吃过始终为 1。报表仅留一处撤销入口。复制成功，撤回后原码失效，独立副本仍可保留。

仅统计已记录数据。未调用外部订单平台，未使用真实私人记录。

[详细记录与证据位置](../../docs/reviews/P1-integration.md)

## D19　换口味与一句话选餐

2026-12-22 · 6239d47 · US11、US20 · [#11](https://github.com/caizifeng06-lab/campus-bites-android/issues/11)、[#20](https://github.com/caizifeng06-lab/campus-bites-android/issues/20)

首页可尝鲜、锁定口味和撤销。口语条件先在本机识别，核对后应用。修复服务异常后改用手选丢失预算、忌口的问题。

冻结 100 句，明确输入 60 句字段全对，另 40 句按预期追问。隔离设备分别复查游客、注册、退出回访和请求失败。

演示中 9 元牛肉炒河粉换为 10 元西红柿炒蛋。注入一次 503 后，手选页仍勾选 12 元和避开花生，应用后两项均生效。

仅覆盖本地规则和隔离数据。真实用户读懂理由与否仍需试点。

[详细记录与证据位置](../../docs/reviews/P1-integration.md)

## D18　周边商家空目录修复与校区复核

2026-12-22 · b208a21 · US28、US30 · [#35](https://github.com/caizifeng06-lab/campus-bites-android/issues/35)、[#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52)、[#53](https://github.com/caizifeng06-lab/campus-bites-android/issues/53)、[#54](https://github.com/caizifeng06-lab/campus-bites-android/issues/54)

隔离演示库原有 36 条校内供给，缺少周边门店。补入两校区待核资料，明确标记历史报价与外卖线索，保留校内当餐筛选。

沿用 dcf6fcb 隔离包。8 项定向测试通过。新建 API 35 设备，游客点按 14 次，查看两校区、进店、图片和配送筛选，共 35 次请求成功。

US28-01 粤海 44 家 116 条，丽湖 36 家 104 条。17 条配送线索涉及 10 家商户。40 个有效图片绑定，缺图保留空位。粤海 15 元午餐仍有 23 个候选。

历史报价、营业和配送情况待现场核实。周边参考条目不进入当餐推荐。

[详细记录与证据位置](../../docs/reviews/P0-nearby.md)

## D17　P0 失败项修复与定向复验

2026-12-22 · f074cbb · US06、US30、US29、US04 · [#4](https://github.com/caizifeng06-lab/campus-bites-android/issues/4)、[#6](https://github.com/caizifeng06-lab/campus-bites-android/issues/6)、[#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45)、[#48](https://github.com/caizifeng06-lab/campus-bites-android/issues/48)、[#56](https://github.com/caizifeng06-lab/campus-bites-android/issues/56)、[#60](https://github.com/caizifeng06-lab/campus-bites-android/issues/60)

修复建档跳过与返回、图片授权失效、对比按钮遮挡和记餐确认等问题。按调整后的范围复查原失败和相邻操作，保留 R03 中断记录。

沿用 d41f4db 的双端等证据。dcf6fcb 隔离包与 d5a09f4 服务分项复测。132 行中 100 项沿用，27 项定向通过，2 项全量暂停，3 项待现场。

18 条故事的 72 项条件中，60 项沿用 R02，12 项复测通过。确认连按仅记一笔，撤销后归零。对比按钮恢复到 50 dp，双倍字号下为 64 dp。

390 dp 双倍字号需上滑查看完整理由。真人读屏、现场试点、整版复验与签发另行核对。

[详细记录与证据位置](../../docs/reviews/P0-targeted.md)

## P0/R02　边界、空态与跨端回执复验

2026-12-22 · ee82524 · US32、US27、US06、US01、US30、US29、US28、US02、US07、US03、US12、US08、US04、US09、US05、US25、US26、US10 · [#1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1)、[#3](https://github.com/caizifeng06-lab/campus-bites-android/issues/3)、[#4](https://github.com/caizifeng06-lab/campus-bites-android/issues/4)、[#5](https://github.com/caizifeng06-lab/campus-bites-android/issues/5)、[#6](https://github.com/caizifeng06-lab/campus-bites-android/issues/6)、[#7](https://github.com/caizifeng06-lab/campus-bites-android/issues/7)、[#8](https://github.com/caizifeng06-lab/campus-bites-android/issues/8)、[#9](https://github.com/caizifeng06-lab/campus-bites-android/issues/9)、[#10](https://github.com/caizifeng06-lab/campus-bites-android/issues/10)、[#12](https://github.com/caizifeng06-lab/campus-bites-android/issues/12)、[#34](https://github.com/caizifeng06-lab/campus-bites-android/issues/34)、[#39](https://github.com/caizifeng06-lab/campus-bites-android/issues/39)、[#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45)、[#47](https://github.com/caizifeng06-lab/campus-bites-android/issues/47)、[#48](https://github.com/caizifeng06-lab/campus-bites-android/issues/48)、[#49](https://github.com/caizifeng06-lab/campus-bites-android/issues/49)、[#50](https://github.com/caizifeng06-lab/campus-bites-android/issues/50)、[#51](https://github.com/caizifeng06-lab/campus-bites-android/issues/51)、[#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52)、[#53](https://github.com/caizifeng06-lab/campus-bites-android/issues/53)、[#54](https://github.com/caizifeng06-lab/campus-bites-android/issues/54)、[#55](https://github.com/caizifeng06-lab/campus-bites-android/issues/55)、[#56](https://github.com/caizifeng06-lab/campus-bites-android/issues/56)、[#59](https://github.com/caizifeng06-lab/campus-bites-android/issues/59)、[#60](https://github.com/caizifeng06-lab/campus-bites-android/issues/60)

修复同秒过期、授权到期、旧稿冲突、反馈操作遮挡与未决按钮。补测游客比较、替换、同名记餐及反馈撤销。

隔离双端与本机服务，原回归 18 项通过、5 项失败、2 项受阻。原包 16 组采集完成，3 组中断，补测分列。

本轮未通过。72 条故事条件通过 60 条，失败 12 条。并发改价保留 14 元，原账仍为 10 元。店菜评分和人数独立。

下一轮复验授权、键盘与底栏、跨端冲突和无障碍操作。现场三项与上线单列。

[详细记录与证据位置](../../docs/reviews/P0-R02.md)

## P0/R01　首轮正常路径复核与问题复现

2026-12-22 · 3d85eb1 · US32、US27、US06、US01、US30、US29、US28、US02、US07、US03、US12、US08、US04、US09、US05、US25、US26、US10 · [#6](https://github.com/caizifeng06-lab/campus-bites-android/issues/6)、[#7](https://github.com/caizifeng06-lab/campus-bites-android/issues/7)、[#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45)、[#47](https://github.com/caizifeng06-lab/campus-bites-android/issues/47)、[#48](https://github.com/caizifeng06-lab/campus-bites-android/issues/48)、[#49](https://github.com/caizifeng06-lab/campus-bites-android/issues/49)、[#50](https://github.com/caizifeng06-lab/campus-bites-android/issues/50)、[#51](https://github.com/caizifeng06-lab/campus-bites-android/issues/51)、[#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52)、[#53](https://github.com/caizifeng06-lab/campus-bites-android/issues/53)、[#54](https://github.com/caizifeng06-lab/campus-bites-android/issues/54)、[#55](https://github.com/caizifeng06-lab/campus-bites-android/issues/55)、[#56](https://github.com/caizifeng06-lab/campus-bites-android/issues/56)、[#59](https://github.com/caizifeng06-lab/campus-bites-android/issues/59)、[#60](https://github.com/caizifeng06-lab/campus-bites-android/issues/60)

修复延迟回执、门店售罄状态、跳过建档、键盘与底栏遮挡，增加紧凑字号、焦点和撤图测试。

两台临时 Android 设备、隔离 HTTPS 和 16 组布局。旧回归通过 19 项，失败 4 项，受阻 2 项。

本轮未通过。72 条故事条件通过 64 条，失败 8 条。双端纠错后原消费仍为 10 元。新包专项结果与原版分列。

下一轮实装复核选定与图片、建档、窄屏、断网及审核。现场三项单列。

[详细记录与证据位置](../../docs/reviews/P0-R01.md)

## D16　凭图回看原餐与换号隔离

2026-12-22 · 3d85eb1 · US08、US30、US29 · [#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52)、[#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45)、[#59](https://github.com/caizifeng06-lab/campus-bites-android/issues/59)

餐单详情、收藏及推荐历史按同一供给的现行授权取图。历史价格与反馈保留当时记录，手填无可靠关联时不补图。

Android 89 项、Lint 和工具 74 项通过。隔离 APK 在 1440×3200 复测上周日午餐，另外核对手填、撤图和第二账号，保留 17 张截图与 10 段录像。

US08-01 回访两次均 3 次点击打开上周日详情，成交 8.5 元，现价 9 元。另一个账号未显示原记录、收藏或推荐历史。
US30-03 撤图后目标图消失，其他菜图、当时的金额及喜欢的感受保留。

独立复跑分级验收，检查弱网、过期授权和相邻分店。

[详细记录与证据位置](../../docs/reviews/development-recall.md)

## D15　高清演示与交叉试用演练

2026-12-22 · fded248 · US10、US01、US30 · [#10](https://github.com/caizifeng06-lab/campus-bites-android/issues/10)、[#53](https://github.com/caizifeng06-lab/campus-bites-android/issues/53)、[#54](https://github.com/caizifeng06-lab/campus-bites-android/issues/54)

按设备请求主图和缩略图，核实三份授权。三窗口演练覆盖选菜、空态、放弃、失访、错误即停和统计。

演示与现场工具 19 项通过。pilot02 保存 32 张原图和 6 段录像。真人样本为零。

US10-01 隔离冷启，首图占 24.8%，选和记各点一次。撤销后重记，重登云端一餐。
US10-02 演练 8 个合成角色，普通与应用各 6/8 完成。
US10-03 按七天回访口径校验分母，缺答单列。
US10-04 注入错误价格后停试，保留五份空表。
US01-01 演示 24 道菜有 13 张对应图，实地核实待做。

合成演练不评价真人效率。现场核价、试用与回访均 FIELD_PENDING。

[详细记录与证据位置](../../docs/reviews/development-pilot.md)

## D14　菜品评价与跨端冲突

2026-12-22 · 7013d24 · US26、US25 · [#60](https://github.com/caizifeng06-lab/campus-bites-android/issues/60)、[#59](https://github.com/caizifeng06-lab/campus-bites-android/issues/59)、[#55](https://github.com/caizifeng06-lab/campus-bites-android/issues/55)

本人可按店或菜找回评价。分店、窗口和规格按供给号区分，改价不换号。少于五人不参与推荐排序。

服务 261 项、Android 83 项与 Lint 通过。offer01 双机有 54 张原图、18 段录像。

US26-01 四个同名目标独立，现价变 11 元，旧餐仍 10 元。
US26-02 仅主动勾选才标注自报吃过，私人笔记未公开。
US26-03 三次重放未重复。过期 3 星稿被拒，重读为 5 星。
US26-04 菜分 4.0 变 4.6，撤回后四人，店分一直为 3.0。

本批不计正式轮次。浏览器联调和现场试用单列。

[详细记录与证据位置](../../docs/reviews/development-offer-reviews.md)

## D13　分店口碑与举报申诉

2026-12-22 · cf0afad · US25、US28 · [#59](https://github.com/caizifeng06-lab/campus-bites-android/issues/59)、[#50](https://github.com/caizifeng06-lab/campus-bites-android/issues/50)、[#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52)

按分店计分，公开前可预览。用窗口、代表菜和短码区分同名店。举报后由不同人员处理隐藏与申诉。

服务 243 项、Android 78 项与 Lint 通过。place02 双机留存 56 张原图与 19 段录像。

US25-01 游客只读，取消登录回原店。另一同名店仍为一人。
US25-02 五档人数与短评可查，四人仅显示样本少。
US25-03 第五人给 2 星得 4.0，改 5 星得 4.6，撤回剩四人。
US25-04 隐藏不计，恢复计一次，三次重放未增加人数。

仅为隔离开发实测。菜品独立计分及累计验收另列。

[详细记录与证据位置](../../docs/reviews/development-place-reviews.md)

## D12　维护小组与审核冲突

2026-12-22 · d114c46 · US05、US09 · [#5](https://github.com/caizifeng06-lab/campus-bites-android/issues/5)、[#9](https://github.com/caizifeng06-lab/campus-bites-android/issues/9)、[#46](https://github.com/caizifeng06-lab/campus-bites-android/issues/46)

学生自愿关联小组，只共享进度。审核断流先查原号，显示冲突当时的差异。

服务 216 项、Android 71 项、Lint 通过。group02 与 change01 共 78 张原图和 31 段录像。

US05-01 建组、取消、加入、退出及重新加入均经两台手机操作。
US05-02 作者撤回后再交，组员不可见证据。
US05-03 11 元申请遇到 14 元新价，明确显示冲突。
US05-04 两端都读到版本 9 的 11 元，原票仍 10 元。
US09-03 写后丢响应按原号确认，未送达原号重交。

12 元至 13 元的旧回归与正式分级复验另计。

[详细记录与证据位置](../../docs/reviews/development-groups.md)

## D11　会话恢复与账本核查

2026-12-22 · 7ae03c4 · US09、US08、US30 · [#9](https://github.com/caizifeng06-lab/campus-bites-android/issues/9)、[#39](https://github.com/caizifeng06-lab/campus-bites-android/issues/39)、[#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45)

重新登录后复核本人、版本、供给与原始回执。旧响应不得复活已删除记录或已撤照片。

服务 204 项、Android 64 项与 Lint 通过。recovery01 覆盖 12 种会话中断。

US09-01 本人可继续填写 8.75 元晚餐，仍需确认。
US09-02 切换账号后无上次输入，第二人账本未变。
US09-03 写后两处过期均查原编号，只有一餐。
US09-04 原餐变化、删除或销售失效均不自动恢复。
US30-03 双机撤图后原图与缩略图失效，刷新后无旧请求。

分项实装不作正式验收。整库一致回退另需备份记录。

[详细记录与证据位置](../../docs/reviews/development-recovery.md)

## D10　主动试算与自愿反馈

2026-12-22 · 6059b43 · US04、US08 · [#4](https://github.com/caizifeng06-lab/campus-bites-android/issues/4)、[#8](https://github.com/caizifeng06-lab/campus-bites-android/issues/8)、[#55](https://github.com/caizifeng06-lab/campus-bites-android/issues/55)

普通记餐无需试算。建议独立确认和撤销，已有明确忌口优先。

服务 190 项、Android 60 项与 Lint 通过。另跑 RECORD、SUGGEST 和 SWAP 专项。

US04-01 太油可仅记录，主动避雷后不再误报公共变更。
US04-02 主动试算四次，确认前未改原账。
US04-03 确认和撤销各写一次，恢复原餐。
US04-04 三次太油只产生待确认建议，另一账号不变。
US08-04 同名 7.70 元餐未被旧 10 元回执替代。

各包分项核对，仍须同一候选累计复验。

[详细记录与证据位置](../../docs/reviews/development-feedback.md)

## D09　一键记餐与本人回执

2026-12-22 · f414f74 · US08、US09 · [#5](https://github.com/caizifeng06-lab/campus-bites-android/issues/5)、[#8](https://github.com/caizifeng06-lab/campus-bites-android/issues/8)、[#9](https://github.com/caizifeng06-lab/campus-bites-android/issues/9)、[#39](https://github.com/caizifeng06-lab/campus-bites-android/issues/39)

分开选定与记餐。新账单可补反馈、撤销。校验原请求号和读回版本。

服务 182 项、Android 54 项与 Lint 通过。receipt01 开发包实装 29 张图、10 段录像。

US08-02 粘贴由本人主动触发，和手填区分来源。
US08-03 已选一次点击，未请求试算或下一餐。
US09-03 双击入一笔，断流先查原号，过期会话未写。

回执版本补丁后仍须多端故障验证，正式轮次未开始。

[详细记录与证据位置](../../docs/reviews/development-receipts.md)

## D08　推荐依据、试算与对比

2026-12-22 · e10bec2 · US02、US07、US03、US12 · [#2](https://github.com/caizifeng06-lab/campus-bites-android/issues/2)、[#3](https://github.com/caizifeng06-lab/campus-bites-android/issues/3)、[#7](https://github.com/caizifeng06-lab/campus-bites-android/issues/7)、[#12](https://github.com/caizifeng06-lab/campus-bites-android/issues/12)、[#55](https://github.com/caizifeng06-lab/campus-bites-android/issues/55)

重排说明名次变化。空结果可试调一个条件。详情和比较复核匹配与规格。

服务 174 项、Android 48 项与 Lint 通过。实装比较 22 次匹配核查。

US02-03 重放 12 组输入、32 个展示位置，不将共同因子误报为升名原因。
US07-03 提高 2 元可选香菇滑鸡饭。
US03-03 保留清淡与避花生，跳过后只余 14 元候选。
US12-02 规格不同与缺价均不出差价。

PREF 长期与本餐忌口并列断言须重跑。

[详细记录与证据位置](../../docs/reviews/development-reasons.md)

## D07　供给与照片双机实装

2026-12-22 · 1d7207d · US01、US30、US05 · [#1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1)、[#5](https://github.com/caizifeng06-lab/campus-bites-android/issues/5)、[#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45)

两台隔离设备分别提交、复核供给与照片。失效图片不得随旧页重新显示。

supply01 共 42 张图、15 段录像。media04 共 59 张图、19 段录像。

US01-03 改价保留原配料截止时间，重新供应仍需核实。
US30-03 撤图后旧地址失效，另一端刷新去图，旧分页拒绝。
US05-03 10 元改到 11 元、售罄再以 12 元恢复，原账 1000 分。

售罄后旧提交按钮仍在，待复测。网页同库联调单列。

[详细记录与证据位置](../../docs/reviews/development-supply.md)

## D06　当餐状态与配料证据

2026-12-22 · f8ae721 · US01、US05 · [#1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1)、[#3](https://github.com/caizifeng06-lab/campus-bites-android/issues/3)、[#5](https://github.com/caizifeng06-lab/campus-bites-android/issues/5)、[#47](https://github.com/caizifeng06-lab/campus-bites-android/issues/47)、[#58](https://github.com/caizifeng06-lab/campus-bites-android/issues/58)

申请售罄须同校异人审核。价格改动与配料证据分开，支持不提交、清空和重新核实。Android 表单见 fe6c13f。

初次 6 项接口反例失败，补至 12 项。开发树复跑 155 项服务测试通过。Android 42 项通过后，追加审核展示测试，专项 5 项通过。

US01-03 公开售罄后不允许旧快照记餐，重新供应要核实价格。
US05-02 只改价不延长配料有效期，证据未知不能视作安全。
US05-03 10.01 元改到 11.09 元后旧账保留 1001 分，供给、规格和图片未变。

手机端新增表单须实装复测。浏览器同库 10 元到 11 元联调属于 US31。

[详细记录与证据位置](../../docs/reviews/development-supply.md)

## D05　按店发现与返回

2026-12-22 · 47c444a · US28 · [#1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1)、[#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52)、[#54](https://github.com/caizifeng06-lab/campus-bites-android/issues/54)

按稳定门店聚合再分页。店内按窗口展示，保留搜索条件与列表位置。

目录服务 7 项和 Android 4 项测试通过。stores01 记录 4 次点击与 2 次返回，固定菜单另测筛选、比较、撤图、改价。

US28-01 南区二楼餐厅实见本餐 24 道，符合条件 19 道。
US28-02 03 面档可见 9 元牛肉炒河粉，有图和缺图项共存。
US28-03 从搜索结果直达详情，返回保留“牛肉炒河”。
US28-04 同名异店与超大门店已做隔离服务测试。

店分与菜分仍待接入。过期、停业和滚动位置还须累计复验。

[详细记录与证据位置](../../docs/reviews/development-stores.md)

## D04　选餐首屏与尺寸

2026-12-22 · 6b88203 · US29 · [#51](https://github.com/caizifeng06-lab/campus-bites-android/issues/51)、[#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52)、[#55](https://github.com/caizifeng06-lab/campus-bites-android/issues/55)、[#56](https://github.com/caizifeng06-lab/campus-bites-android/issues/56)

宽幅主图与价格、窗口、核实时间并列呈现，露出直接选定和换一道。暖白背景，次要操作减色。候选版本改为 0.6.0（6）。

前一构建 33 项 Android 单测通过。layout02 主设备与 catalog02 同菜单对照。6b88203 另行干净构建，主屏原始截图测量主图占内容区 24.8%。

牛肉炒河粉 9 元，03 面档，比默认预算少 6 元。主图从 88 dp 缩略图增至约 208 dp 高，默认字号下直接选定可见。

五种屏幕与三档字号交叉复验中。推荐名次依据需另测，后级功能尚未开始。

[详细记录与证据位置](../../docs/reviews/development-home.md)

## D03　当餐供给、授权图片与独立演示

2026-12-22 · 111a740 · US01、US30 · [#1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1)、[#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45)、[#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52)、[#53](https://github.com/caizifeng06-lab/campus-bites-android/issues/53)、[#54](https://github.com/caizifeng06-lab/campus-bites-android/issues/54)

校验核实凭据、窗口与报价。支持本人授权投稿、缩略图审核、错图举报和撤回。固定七菜、合成演示和历史资料分库。

服务端 131 项、演示工具 6 项通过。catalog02 中游客实机完成 4 次点按、4 次滑动、2 次返回，3 次公开图片成功响应、0 次私人写入。

30 道合成午餐中 16 道有授权图，默认 15 元可选 23 道中 13 道有图。详情可查参考图、供给来源和有效期。取消照片登录后回到原菜。

原参考图仅 450 或 500 像素。需双端复验投稿、审核、失效与撤权。实地核价 FIELD_PENDING。

[详细记录与证据位置](../../docs/reviews/development-catalog.md)

## D02　注册、建档与返回目标

2026-12-22 · 6d9926b · US27、US06 · [#6](https://github.com/caizifeng06-lab/campus-bites-android/issues/6)、[#9](https://github.com/caizifeng06-lab/campus-bites-android/issues/9)、[#55](https://github.com/caizifeng06-lab/campus-bites-android/issues/55)

注册后显示可跳过口味卡。少吃辣只影响排序，完全不吃辣与本餐限制合并。登录或注册完成后保留原操作目标并重新校验。

Android 26 项、服务端 122 项通过。API 35 主设备 auth01 两段录屏、四张原图。

粤海、15 元、香辣的新号首选 12 元宫保鸡丁饭。另一个新号从我的注册，跳过后回到我的，未自动写收藏。

跨账号草稿隔离与失效恢复仍要在最终设备复验。

[详细记录与证据位置](../../docs/reviews/development-identity.md)

## D01　云端版本与恢复

2026-12-22 · a418d11 · US32 · [#34](https://github.com/caizifeng06-lab/campus-bites-android/issues/34)、[#39](https://github.com/caizifeng06-lab/campus-bites-android/issues/39)、[#47](https://github.com/caizifeng06-lab/campus-bites-android/issues/47)

目录与媒体版本不能倒退，配置按校区比较，登录态结束时清空内存。旧库恢复查最高修订的所有回执，同版本删除优先，残缺迁移不开放读取。

原客户端两条新断言失败，修复后 22 项单测通过。服务端迁移 10 项、账本 8 项，完整 117 项通过。

合成恢复同版删除与写入的两种顺序均保留删除。丽湖 v2 与粤海 v1 的个人资源及回执按现行校区返回。

需在同一最终构建复验沙箱、升级回退和双设备切换。

[详细记录与证据位置](../../docs/reviews/development-cloud.md)
