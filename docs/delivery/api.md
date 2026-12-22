# 0.6.0 接口变更与回退

沿用 [v2 基线](../050/contract-v2.md) 的服务端会话、修订号和错误结构。调试包只连接隔离 HTTPS，使用 [演示入口](demo.md) 创建临时库。旧版客户端的读请求和未填写的档案字段继续兼容。以下内容按实际开发情况追加，不代表正式服务已升级。

|调用方与操作|请求约束|响应与分页|失效与恢复|
|---|---|---|---|
|游客及本人读取目录|GET /v1/menus、/v2/offers/{id} 或 /v2/compare，指定校区、日期、餐次|目录原分页不变。referencePriceCents 单列。verifiedAt、expiresAt 与 supplyState 表示本次核实。placeId 标识分店，无法核实窗口时 windowId 为空|同名跨窗口证据不符、缺价和过期只显示参考。混合版本或分页冲突重新加载|
|本人建档与撤销|POST /v2/me/profile，requestId、base、data。跳过仅传 onboardingState 为 skipped，保存为 completed。strictNoSpice 为布尔值|读取 /v2/me 返回本人最新档案及版本。原 spice 仍是软性偏好。名次使用 effective.strictSource 区分来源|未知提交查询 /v2/me/requests/{id}。409 重新读取，退出清空草稿与内存图。撤销通过 /v2/me/undo 指向原请求|
|游客或本人按店找菜|POST /v2/directory，沿用选餐校区和本餐条件，kind、q、onlyActive、onlyImages、maxPriceCents 等限定搜索。传 placeId 查店内|items 为分店或店内菜，total、version、nextCursor，limit 1–100。门店按稳定 ID 分页。available、matched、pending 和 minPriceCents 分开。个人匹配不改变全店总数|换号、供给到期、撤图或条件变化后不复用游标。409 从首页重新加载，404 返回列表|
|查看菜图与历史餐次|GET /v2/media/{offerId}/{revision}/{sha256}。原图与变体需逐一符合授权，客户端选足够宽的最小原有变体|媒体附 offerId、作者、来源、期限、许可。餐次读取时动态投影当前许可。所有图仅在内存中使用|撤图、过期或关闭策略后 404，保留菜名、窗口和价格。未授权图不自动换成其他照片|
|学生投稿、撤回和举报，维护者复核|/v2/media-changes 及其详情、review、withdraw，/v2/media-missing 按校区授权。详见[媒体契约](catalog-server.md)|本人及校区授权范围内最近 200 条。提交核实供给号与修订，授权原图和小图合计不超过 1 MiB|未登录要求认证，禁止自审。拒绝授权不传图。版本冲突重新读取，不用还原旧库恢复已撤销许可|

## P0 追加接口差异

以下相对路径均沿用原 JSON 和本人会话约定。[逐行接口表](web-api.csv)分列版本、错误、重放和七类验收条件，[Web 交接](web-api.md)区分已测服务与未完成的浏览器联调。

| 入口及提交 | 关键输入和响应 | 核对或恢复 |
|---|---|---|
| POST /v1/changes · `d36150a` | 价格只传元，读取 priceCents 整数分。旧端双空数组或仅回传单侧原声明不清空也不续期。显式 ingredientMode=clear 须两空数组，verify 须两数组和 ingredientProof | [配料证据](supply-contract.md)到期后不可当作确认不含。价格修订不改成交快照。异人审核 HTTP 200 也要检查 result |
| POST /v2/media-changes/{id}/withdraw · `1d7207d` | 仅作者提交 reason。撤回成功时 state=withdrawn，withdrawn 是秒数，withdrawal 是撤回理由，explanation 是原审批意见。字段已存在，本次调整显示优先级 | 同作者同理由可重放。撤回后旧公开 URL 404，失效分页 409，清内存旧图并重读当前版本。见[双设备实测](../reviews/development-media-return.md) |
| POST /v2/selection · `7e719a2` | [解释重放](rank-replay.md)使用相同餐境及有效条件。items 最多三项，shortReason 为短句，budgetGapCents 为剩余预算分。factors 含 source、points、withoutRank 和 promoted，近期间接变化单列 comparison | requestVersion 用于请求重放比对，不能替代三版本或供给 revision。换菜、确认与普通排序分别解释。个人 skipped 不写公共售罄 |
| POST /v2/selection · `e10bec2` | 过滤后空结果附 trials。按预算、地点或清淡逐次只变一项。addedCount 为可新增总数，added 至多三项。原上限 12 元遇 12.01 元菜品，suggestion.priceOverCents 为 1，整元预算升至 13 元时 deltaCents 为 100 | 用户主动接受后重查。试算不放松忌口、不改档案。与本人反馈试算 /v2/preview 分开 |
| POST /v2/selection/inspect · `e10bec2` | context 传校区、业务日、餐次和三版本，可带本餐筛选。offers 是 1–2 个互异的供给 id 与 revision 对象。按原顺序返回 matches、matchReason 和 budgetGapCents，不分页、不记餐 | 供给失效时差额为 null，超预算时为负。重复 ID 400、游客查昨天 401、供给消失 404、旧修订 409。GET /v2/compare 的 differenceCents 仍表示同规格左价减右价 |
| POST /v2/me/meals 和 GET /v2/me/requests/{requestId} · `f414f74` | 普通记餐只传 requestId、个人 base、data.offer 与 data.context。主动粘贴新建传 source=粘贴，手填仍传手填，编辑不改来源。当前成功用 result.id 定位餐次 | 断流先查[私密回执](receipt-api.md)。旧回执不返正文，仅本人现存对应记录可附 liveMealId。刷新本人列表核对后再打开，缺定位不可猜测或重复补记 |
| POST /v2/selection · `6059b43` | 兼容原解释字段。feedbackSuggestion 为 null 或含 action、mealId、sources、threshold、campus、config_version 的待确认建议。effective.lessOilSources 列出生效餐次号，effective.avoidedMealSources 列出 mealId 与 offer 对 | 同一餐重复编辑只算一次。多条少油作用只加一次分。建议不改口味或忌口。游客与无关账户看不到他人的建议和来源 |
| POST /v2/preview · `6059b43` | 本人主动展开才调用。context 带餐境和三版本，建议带当前个人 base。旧餐传 mealId，省略 action 保留原范围。未记餐传 offer 与 context.revision。before、after 和非空 next 均须与外层同一快照 | 旧餐 next 为 null。未记餐的 keep=false 只去掉下一餐预测中的临时忌口。试算不落账。缺版本 400、会话无效 401、他人餐次 404、版本变化 409，重读后再决定 |
| GET、POST /v2/me/feedback · `6059b43` | GET 读取本人已有反馈。POST 传 requestId、base 和 data.mealId。采纳时只传目标餐次、action=以后少油 和 confirmSuggestion，带完整 sources、campus 与 config_version。服务在同一事务核对后只改变目标餐作用 | 退回仅记录保留评分与原因，delete=true 清除该餐反馈。/v2/me/undo 指向原请求号。冲突重读，不自动应用旧建议。断流先查本人回执。详见[三种作用范围与撤销](feedback-api.md) |

## 会话恢复与维护小组

| 入口及提交 | 请求及业务结果 | 恢复与权限 |
|---|---|---|
| POST /v1/register、/v1/login、/v1/logout · `7ae03c4` | 注册和登录只传 user、password。注册固定为学生。登录会话 8 小时，expires 是整数秒，到期当秒失效。退出传空对象，撤销当前会话 | 401 清当前身份。原账号重新登录后复核版本，换号丢弃前一人的表单和迟到回执。维护身份不授予其他账号的访问权 |
| GET /v2/me、/v2/me/requests/{requestId} · `7ae03c4` | 本人读档与核对原请求。个人 base 必须为 0 至 9223372036854775807 的整数。旧回执须核对 currentRevision，已删除记录不返回 result 或 liveMealId | 仅本人查原号且确认 404 时，允许用原 base 和原内容重试。409 重读并再次确认。503 ledger_inconsistent 或 migration_required 时暂停个人读写。[恢复测试](account-recovery.md)另列部分回填、整库恢复限制 |
| GET、PUT、DELETE /v1/data/{user} · `7ae03c4` | 旧整库请求本人 410 upgrade_required，跨账号 403。仅保留负向回归 | 旧备份不可用于故障降级。私人快照、回执及旧备份不进入管理代理 |
| GET、POST /v2/groups · `6a1e589` | GET 只传 campus。返回 items 组卡、changes 脱敏进度与本人关联未读数 unread。POST 传 requestId 为 UUID、campus 和 2–12 个汉字的 name，建组者自动加入 | 学生本人自愿操作。组卡不返回成员名单。组员不见他人的证据、原申请正文、审核理由或冲突快照。维护者浏览须有校区权限，不能代学生建组 |
| POST /v2/groups/{id}/join、/leave · `6a1e589` | 各传 requestId 和 baseRevision，后者为当前组修订，取正整数。成功返回当前 group 与 replay。组修订从 1 开始，增退各加 1 | 同号原内容重放返回当前组卡。改内容重用原号、旧修订或重复状态返回 409。离组后本人仍可追踪已提交的申请。组员、创始人都不自动获得审核权 |
| POST /v1/changes、GET /v1/changes 及 /v1/changes/{id} · `6a1e589` | 可选顶层 groupId 仅限当前同校区学生组员。无此字段沿用个人纠错。原号、traceId 和 requestId 一致，组内重复待审返回 409。列表含 mine、canReview、canWithdraw、unread，个人详情可能无本人标记 | 未知结果按原号查证，核对校区、供给、操作、证据、组号和价格。缺号或不一致保留表单，不当作提交成功。组员身份不能代查他人申请 |
| POST /v1/changes/{id}/withdraw、/read · `6a1e589` | 均传空对象，仅申请人可用。待审才可撤回。已采纳、已驳回或版本冲突才可标记已读。两种操作按原号重复均幂等 | 非本人 404，状态不符 409。已撤回不可再审核。已读不改原审批结论或目录版本。与媒体撤回分开 |
| POST /v1/changes/{id}/review · `6a1e589` | 授权异人提交 ok 和 reason。HTTP 200 仍须看 result。版本冲突时按 old、item、current 区分原值、申请值及审核当时的状态，conflictReason 说明原因。缺供给 current 为 null，非供应时 priceCents 为 null | 快照随审核冻结。再次纠错前重读现价，不能把历史 current 当成最新。售罄申请如已过餐或不可供应，409 保留待审。未知结果重新查原号、结论及理由。旧记录缺快照时不猜测 |

## 公开评价与个人账本

[分店 #59](https://github.com/caizifeng06-lab/campus-bites-android/issues/59) 和 [菜品 #60](https://github.com/caizifeng06-lab/campus-bites-android/issues/60) 的服务修订分别为 `cf0afad`、`fe67ef5`。[评价契约](reviews-api.md)列出请求示例与旧版本迁移，[接口验收表](web-api.csv)区分本人、公开、审核三类权限。

- 以 /v2/reviews/place/{placeId} 和 /v2/reviews/offer/{offerId} 区分分店与稳定供给。GET 可匿名，PUT 与 DELETE 用学生本人会话、requestId 和 baseRevision。公开短评未选择关联时不带个人记餐编号。旧版本先重读核对，未知结果沿用原请求。
- GET /v2/reviews/mine 仅查本人当前校区，撤回后移出列表。举报、申诉与审核操作使用评价号。队列按校区授权，申诉由其他维护者处理。不得使用管理权限代读个人账本。
- 观察 rating_version，拒绝倒退或过期分页。ratingSummary 和 placeRatingSummary 在展示时读取。已成交、已审核的快照不补写。少于五人不公布均分，推荐使用的菜分与店分独立，评分变化不使记餐失效。
- 旧表升级在同一事务内迁移并核对外键、旧请求回放与撤回状态。若中途失败，整笔回滚。降级时停止两类新写入，保留完整新库和事件，在隔离副本验证旧读者。严禁把菜评分合并入店评。

## 迁移与隔离核对

旧库升级前核实一致副本，旧删除回执优先，残缺账本返回 503。见 [US32 恢复测试](us32-server.md)。新档案字段在原分项表保存。媒体申请及变体通过增量表安装。只在临时库重演，历史隐私、个人反馈不得直接公开。回退前保留撤权与审核事件，无法核对时关闭相关展示，先在一致副本上复验旧读者。

推荐、试算与记餐追加沿用现有表与请求路径，新增只读 inspect。旧端缺少配料时效、试算、回执定位或撤回提示时，客户端应重读并保守展示。旧服务不支持粘贴来源时保留草稿，不改成手填。回退前检查已撤图片仍不可访问、历史价格不变、私人记录不经管理代理。

US09 沿用现有账本，不改表。US05 在初始化事务内增设 menu_groups、menu_members、menu_group_requests、menu_change_reads 和成员检索索引。旧申请保留原记录，小组关联与冲突快照写入原申请 JSON。[隔离升级与回滚专项](../../server/test_maintenance_groups.py)验证旧申请可审、失败回滚、外键检查及重启后可查。旧服务不支持小组或撤回时，应停止相关写入并保留现有表、成员修订和已读状态，不能静默改为个人提交。回退前在隔离副本检查已撤申请不能获批，冲突快照未变，旧价账单仍可查。专项结果与暂未完成的 Web 验收分列于[交接记录](web-api.md#账号恢复与审核专项证据)。

US04 沿用原餐次、反馈、请求回执和撤销记录，无新增表。旧服务缺少建议目标、来源或校区配置时，不显示直接采纳按钮。管理端不得代理私人试算、反馈、推荐来源或回执。[临时库专项](../../server/test_feedback_scope.py)覆盖三种作用、同菜单试算、授权、来源和撤销。超时、限流及服务异常待独立验证，详见[交接表](web-api.md)。

[建档及来源](us06server.md) · [目录、照片与实测](catalog-server.md) · [控制台协作边界](../console/README.md)
