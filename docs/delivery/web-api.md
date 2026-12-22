# 食间 Android 与 Web 管理接口交接

[逐项接口差异与验收表](web-api.csv)覆盖 87 个调用或联调任务，P0、P1、P2 各 54、26、7 行。原有 11 项管理提案、旧约定列和 P0 证据继续保留。P1 更新 26 行，新增[服务调用与复测索引](P1-api.md)，涵盖 US11、20、13、14、15、19、16、31。按编号可查故事、Issue、责任端、方法、相对路径、参数、响应片段、权限、兼容、错误、重试、七类条件、测试入口和未接项。首次对照的合并基线为 `e1ba87f`，Web 端来源为 `ae2d083`。

## 周边目录联调

[补验记录](../reviews/P0-nearby.md)对应 b208a21。演示库补入 80 家周边门店、220 条待核参考供给，沿用既有目录和绑定接口。管理端核对校区、来源及有效期时，应将历史参考与在售供给分开。此次仅改隔离演示数据，未调整生产配置。

## P1 开发交接

当前 87 行中，80 行有对应服务专项通过记录。LINK 使用独立临时浏览器与手机实装验证，手机先记 10 元，网页异人审核通过 11 元新价，目录更新而旧账保留。Web 模拟另列，没有将该次联调重复计数。

管理接口从 `a2cbb6f` 起按校区提供隔离服务。先用 [P1 接口索引](P1-api.md) 核对服务专项、提交范围及未测项，再按 CSV 的编号定位参数和响应片段。下表中 P0 的历史结论保留原受测边界。

- 管理台读取生效策略用 `GET /v2/admin/config?campus=...`，普通客户端仍用 `GET /v2/bootstrap`。管理员取 `values`、`editable` 和起止时间，审核时区分草稿修订、策略基准版本与实际生效版本。
- 地点树与申请列表分开。后者用 `GET /v2/admin/venue-changes`，带 campus 和可选 state、cursor、limit。食堂热度在 `summary.heat.items` 每个窗口下读取，不能从整校的 verified 推算就餐人数。
- 管理接口的服务测试与网页开放记录分别核对。浏览器实验代理未开放 `/v2/admin/`。LINK 与 ADMIN-SOLD 使用已有的 v1 目录路径，不能外推其他路由已接通。超时、限流和 5xx 仍需逐项注入复测。

## P0 历史对接变化

| 编号及提交 | 服务行为 | Web 对接边界 |
| --- | --- | --- |
| PRICE · `d36150a` | [价格与配料](supply-contract.md)保留旧端单侧或双空数组的原证据时限。明确清空须发 clear 和两空数组，重新核实须发 verify 和证据 | 原型如只改价，传 omit 并省略两数组。不要将未经核实的声明补入申请 |
| MEDIA、PHOTOS、PRIVATE-PHOTO、WITHDRAW · `1d7207d` | 服务已有 withdrawal 和 explanation，修正客户端显示顺序。撤回原因与历史审批意见分开，旧图失效。见[撤图复测](../reviews/development-media-return.md) | 有权查看申请时先说明撤回原因。不得代作者撤回。两个 Android 端的演练不能作为浏览器联调 |
| SELECT · `7e719a2` | [同菜单对照](rank-replay.md)区分直接贡献、共同口味和间接换位。已跳过只影响个人筛选 | 不代理个人推荐，不将个人反馈和账本引入管理站 |
| TRIAL、INSPECT · `e10bec2` | 前者复用推荐请求的空结果，分别给整元调额和实际超价。后者对一至两项供给只读检查本人匹配。见[服务复测](../reviews/development-reasons.md) | 两项均未放行管理站代理。公开比价继续返回同规格左右价差，不能拿个人预算差替换 |
| MEALS、HISTORY、RECEIPT · `f414f74` | [本人账本](receipt-api.md)记录粘贴来源，旧回执只在本人相应记录仍存在时给 liveMealId | 明确禁止代理。后续核对成交快照时只提交脱敏断言，管理网页不能索取私密回执 |
| SELECT · `6059b43` | [US04 反馈范围](feedback-api.md)补充待确认建议 feedbackSuggestion、生效来源 effective.lessOilSources 和 effective.avoidedMealSources。达到阈值仅提示，采纳前不加分 | 不向管理页面传递个人推荐、建议、餐次编号或偏好来源。游客建议为 null，来源数组为空 |
| PREVIEW · `6059b43` | 本人主动调用 POST /v2/preview，服务比较同一菜单的 before 和 after。旧餐 next 为 null，未记餐时可另读 next 预测。普通记餐及本地预览均不触发 | 禁止管理代理。此项与 TRIAL 的空结果调条件分开。试算不写账，不替代本人确认 |
| FEEDBACK · `6059b43` | GET /v2/me/feedback 只读本人，POST 同路径处理单餐修改、采纳或撤回。确认时校验目标、完整来源、校区配置和个人版本，保留原评分、原因和备注 | 禁止管理代理。维护校区权限不授予私人账本访问权，原始反馈不得进入公共评价或管理审计正文 |
| REGISTER、LOGIN、LOGOUT、ME、RECEIPT · `7ae03c4` | [账号恢复](account-recovery.md)核对会话有效期、版本和删除事件。仅同一账号重登后再按原号查证。换号不得保留前一人的草稿或迟到响应 | 登录、退出继续走已有实验代理。注册、本人快照和原始回执不可代理。管理身份复核另见 SESSION |
| LEGACY-GET、LEGACY-PUT、LEGACY-DELETE · `7ae03c4` | 旧备份三种方法均对本人返回 410，对他人返回 403。只在临时库负向测试 | 不接入、不请求旧快照，不能拿旧快照替代损坏账本 |
| GROUPS、GROUP-CREATE、GROUP-JOIN、GROUP-LEAVE · `6a1e589` | [维护小组](../../server/maintenance_groups.py)使用自身修订，组卡只列人数与本人状态。加入、退出不授予目录权限 | 不代理小组路径。不要从组名、创始状态或进度推断审核权限 |
| GROUP-SUBMIT、CHANGES、DETAIL、CHANGE-WITHDRAW、CHANGE-READ · `6a1e589` | 目录申请可附 groupId。组员看脱敏进度，原申请人可撤回待审、标记已读。退出后仍可跟踪本人申请 | 原有授权列表和详情可用。管理站不得代学生关联小组、撤回或标为已读。个人和小组权限分开 |
| DECIDE · `6a1e589` | [目录审核](../../server/catalog_store.py)记录冲突原因及当时的供给快照。HTTP 200 可能是版本冲突。快照不随之后的改价改变 | 按 result 展示结论，分列原值、申请值、审核时快照。再申请须重读当前目录，禁止拿旧快照直接重提 |
| PLACE-REVIEWS、PLACE-RATE、PLACE-WITHDRAW · `cf0afad` | [分店评价](../reviews/development-place-reviews.md)按稳定分店号直接计分。同校同名分店使用短码区分，少于阈值只显示人数和样本少 | 公开查询的游客响应没有本人评价。管理站不代学生评分、修改或撤回 |
| OFFER-REVIEWS、OFFER-RATE、OFFER-WITHDRAW · `fe67ef5` | [菜品评价](../reviews/development-offer-reviews.md)按稳定供给号隔离分店、窗口与规格。调价保留评价和原消费金额 | 公开读需区分菜品评分与分店直评。本人写入、撤回和餐次关联禁止代理 |
| REVIEW-MINE、REVIEW-REPORT、REVIEW-APPEAL · `fe67ef5` | [本人列表与治理](reviews-api.md)以当前账号读回评价，举报和申诉按评价号与修订核对。举报不会自动隐藏原评价 | 个人列表、举报提交与申诉均由本人操作，管理站不得代理或索取个人反馈 |
| REVIEW-QUEUE、REVIEW-DECIDE · `fe67ef5` | 原生校区审核员按目标与允许动作复核，回避作者、举报人及申诉的原决定人 | 原生队列含待复核短评，实验代理未放行。P1 REVIEW-REPORTS 当时为独立脱敏治理提案，现见 P1 索引 |

工作区先后用十一组临时库专项复验 108 项。供给 13、媒体 7、原输入重放 11、条件试算 4、详情匹配 3、本人回执 8、反馈范围 8、账号恢复 14、小组与审核 12、分店评价 17、菜品评价 11。原 `f8ae721` 干净工作树的 12 项供给专项仍作历史依据。US04 的[专项 8 项及当时服务全量 190 项](feedback-api.md#5-开发验证)有重合。各专项在相关接口行共用一次结果，不与全量数重复累计。提交号定位功能变化，各批次结果不代表同一最终提交的全量复验。

## P0 R01

修复 `26f3a52` 在 [US28 店铺供给](https://github.com/caizifeng06-lab/campus-bites-android/issues/47#issuecomment-7925653916) 的 `POST /v2/directory` 增加门店信息。搜索结果的 `items[]` 和进店的 `store` 使用相同口径。请求和鉴权不变。

| 字段 | 示例 | 读取规则 |
| --- | --- | --- |
| locationHint | 05 号窗口 | 字符串，只展示同门店的已有位置。空串表示无可靠位置 |
| soldOut、pausedOffers | 1、0 | 当餐售罄、暂停供应的菜数，合计为 unavailable |
| pausedWindowOffers、closedOffers | 0、2 | 窗口暂停和关闭涉及的菜数，合计为 closed |

四个计数均为非负整数，按全店统计。搜索命中一项时仍显示全店分项。若旧端缺字段或分项与合计不一致，只展示较宽的状态范围。隔离测试 `tests/branch-fields-tls.log` 对照卡片和店内响应，并证明待审核的暂停申请不改变公开供给。`tests/server-store.log` 覆盖同店多窗口、售罄、暂停和复业后重新核实。Web 模拟和浏览器联调尚未运行。

冻结服务 `3d85eb1`。本轮全量服务单测 261 项通过，另用 [实际 HTTPS 请求](../../tools/test_handoff_tls.py) 覆盖先前未测的 14 行。用 `python tools/test_handoff_tls.py -v` 在仓库根目录复跑。脚本自动创建仅回环可达的临时 TLS 服务、演示库与合成账号，结束即清理。隔离证据为 `rounds/P0/R01/tests/handoff01.log` 和 `server.log`。这一专项不启动网页，不接公网，接口路径和业务参数未改变。

- 健康、配置、两种目录、详情、比较、按店查询共七项。两菜差价为 −50 分，空搜索没有下一页，越校详情返回 404，超出分页上限返回 400。
- 窗口暂停申请在采纳前不影响公开供给。缺图列表、投稿、举报、审核列表、私有预览和审核决定走同一个临时库。拒绝匿名和越区请求，投稿同号改内容返回 409。采纳仅增一版。举报采纳后旧图 404，另一家同名菜仍有图。
- 操作范围、待补错误路径与 Web 对接状态见逐行交接表。页面接入及跨端复验分别留证，不能由后端用例替代。

P0 时点仅 54 行服务专项有证据。当时另 33 行服务实测、全部 Web 模拟及跨端实测为 NOT_RUN。超时、限流、服务异常、空数据与权限边界按各行列明的范围补验。没有一行已完成七类正式验收。不得为补齐网页实测栏而放开私人代理。

## 评价专项与网页治理边界

[分店专项](../../server/test_reviews.py) 17 项和[菜品专项](../../server/test_offer_reviews.py) 11 项均采用临时 SQLite 及隔离会话。对应 [US25 #59](https://github.com/caizifeng06-lab/campus-bites-android/issues/59) 与 [US26 #60](https://github.com/caizifeng06-lab/campus-bites-android/issues/60)。在仓库根目录用以下命令复跑两个专项。

```powershell
python -m unittest discover -s server -p "test*reviews.py" -v
```

分店和菜品的公开均分、分布与样本计数各自独立。目录、菜单和推荐上的摘要属于读取时的投影。评价集合版本 `rating_version`、本人单条评价 `revision`、业务供给修订和目录三版本不能互换。跨账号、校园、筛选条件或游标失效时重新读第一页。申诉与举报对象使用评价号，评分和撤回使用分店号或供给号。详情见[评价接口与升级复测](reviews-api.md)。

P0 原生 `GET /v2/reviews/queue` 供同校区授权维护者查看待核查的评价条目，`POST /v2/reviews/{reviewId}/decide` 按允许动作处置。P1 的 `REVIEW-REPORTS` 对应 `GET /v2/admin/review-reports`，要求脱敏治理信息和独立能力校验。原生路径可用不代表管理代理已开放。网页验证必须另留浏览器、同库双端及权限证据，不能沿用单端或两个 Android 客户端的结果。

## 账号恢复与审核专项证据

在仓库根目录可复跑以下两组临时 SQLite、进程内 WSGI 测试，均不需要外部服务或真实账号。

```powershell
python -B -m unittest discover -s server -p test_account_recovery.py -v
python -B -m unittest discover -s server -p test_maintenance_groups.py -v
```

**US09，D11，`7ae03c4`。** [恢复专项](../../server/test_account_recovery.py)14 项通过，已包含在当时服务全量 204 项中。账号在两个独立会话间保持同一版本，退出仅撤销当前会话。刻意中断写后回执，在另一个会话查原号并重放，仅有一餐。删除后再查旧号不返回 result 或 liveMealId。若旧表部分恢复导致已删餐次、反馈或历史复现，服务以 503 阻断，不能当作空集合。完整旧库若内部仍自洽，须另核外部备份历史和删除记录。[APK 的 12 种会话中断](../reviews/development-recovery.md)另行计证。

**US05，`6a1e589`。** [维护小组专项](../../server/test_maintenance_groups.py)12 项通过，已包含在本批服务全量 216 项中。通过创建、退组再加入、越权拒绝、写后失联、并发审批、组修订竞争、回执前中断回滚、旧目录增量升级和重启复查。两条价格用例分别核对以下情况。

1. 12 元原餐，先采纳 13 元，随后审核 14 元申请得到版本冲突。推荐与比价采用同一目录版本，另一份同规格菜为 13 元，差价 0，旧账仍为 1200 分。窗口复业后须逐道重新核实。
2. 12 元原价，13 元申请尚待审，另一人先改为 14 元。审核时保留 1400 分的 current，再改为 15 元，旧申请回查仍为 1400 分。本人和有权维护者可查，组员进度不含 current、conflictReason 或证据。过期且无对应供给时 current 为 null，非供应时 priceCents 为 null。售罄申请若因过餐或不可供而返回 409，仍为待审，不能视作已决。

DECIDE 行的 10、11、14 元为跨端验收示例。另有[双 Android 故障验证工具](../../tools/change_recovery_journey.py)，在独立测试库注入损坏回执、重复点击、未送达和并发改价。P1 已在同一临时数据库完成 [LINK 改价流程](../reviews/P1-integration.md)的浏览器与手机实测，另 86 行保留各自证据边界。

## 当前协作边界

Python 端维护共享会话、目录、媒体、权限、审核、迁移、审计和联调工具，Android 端负责学生操作、刷新和隔离设备证据。Web 端维护页面、交互、实验代理与站点。没有管理页面时，先验服务和 Android，再补同一业务的网页实操。未交付的跨端项必须保持开放。

- [接口原表](../console/contracts.md)中的授权 HTTP 与 [Web 实验代理](../../console/vite.config.ts)有不同范围。[当前请求适配](../../console/src/api.ts)走相对服务路径，只有隔离 lab 使用 `/_lab` 前缀。默认演示模式使用合成数据。代理当前仅覆盖登录、退出、当餐目录、纠错列表与详情、提交与审核、bootstrap 及已公开图片。新增接口要逐个协商白名单，不能开放整段私有路径。
- [服务入口](../../server/server.py)分发目录读写、私人账本、推荐、门店查询及照片请求。既有 [场所](../../server/venue.py)、[配置](../../server/policy.py) 和恢复工具中的函数或管理员命令不代表已有管理 HTTP。管理网页不得访问 `/v2/me` 及其子路径、`/v2/preview`、个人推荐、旧个人备份、口味、原始评价或任何人的认证凭据。
- 已有可用表示代码中存在对应路由。需扩展表示现有操作还缺能力或联调。待实现的路径和样例均为协商提案。已验证须有同版实测材料。开发版截图、旧版测试、网页按钮和本文的静态校验都不能独立支持已验证结论。
- 开发基线可复查 [111a740](https://github.com/caizifeng06-lab/campus-bites-android/commit/111a740) 的供给和媒体、[a418d11](https://github.com/caizifeng06-lab/campus-bites-android/commit/a418d11) 的回执和校区版本、[84a2f0e](https://github.com/caizifeng06-lab/campus-bites-android/commit/84a2f0e) 的客户端版本检查及 [47c444a](https://github.com/caizifeng06-lab/campus-bites-android/commit/47c444a) 的门店聚合。使用 [32 条用户故事](../course/用户故事与验收.md) 和 [128 项验收](../course/forms/逐项验收.csv) 判断当前分级。

## 原管理接口提案逐行对照（P0 归档）

表内“提案”按原未开放表的正文顺序编号。以下为 P0 时点的原始缺口，用于追溯。最新实现以 [P1 接口索引](P1-api.md) 和 [CSV](web-api.csv) 为准。

| 提案 | CSV 编号 | P0 归档缺口 |
| --- | --- | --- |
| 01 会话 | SESSION、LOGIN、LOGOUT | 现有登录返回角色与校区，尚缺独立管理许可和撤权复核 |
| 02 账号 | USERS | 需授权筛选与分页，只可返回最小管理标识 |
| 03 授权 | ACCESS | 缺账号管理员初始化、独立权限、最后有效管理员保护与在途写入撤权 |
| 04 工作台 | SUMMARY、HEAT | 缺完整统计。匿名浏览与自愿就餐分别计数，未采集显示未知 |
| 05 申请 | CHANGES、DETAIL、QUEUE、QUEUE-ONE | 原列表最多 200 条。需按授权范围筛选、再分页，返回全量总数与当前差异 |
| 06 场所 | VENUES、VENUE-PREVIEW、VENUE-CHANGE、VENUE-REVIEW | 公共发现已有聚合，维护层级、影响预览和异人审批需新增授权接口 |
| 07 售罄 | SOLD、ADMIN-SOLD、WINDOW | P0 服务已增当餐变更，P1 管理端复用冻结后的操作与恢复规则 |
| 08 投稿 | SUBMIT、PRIVATE-PHOTO | 已有 JSON 自摄投稿与私有预览，原 multipart 方案不能直接调用 |
| 09 媒体 | GAPS、REPORT、PHOTOS、PHOTO-REVIEW、WITHDRAW、ADMIN-MEDIA、ADMIN-ACTION | 原作者撤回与审核人处理举报权限不同。管理分页、独立能力和历史仍缺 |
| 10 配置 | EFFECTIVE、DRAFTS、DRAFT-ONE、CONFIG 系列 | 可读当前公开配置。管理写入、预览、撤稿、发布、历史与回退待实现 |
| 11 审计 | AUDIT、REVERT | 原申请能回读，缺按资源追踪、原子成功审计和基于当前修订的反向申请 |

## 数据和错误处理

餐境指 `campus` 校区字符串、`day` 营业日 YYYY-MM-DD 与 `period` 餐次字符串。供给申请 item 使用 `checked` 传营业日。三版本是同一 bootstrap 的 `catalog_version`、`media_version`、`config_version` 非负整数，供给另有 `revision`。配置按校区分开比较。跨校切换后清旧页，不接受小数、回退版本和过期分页。时间以服务端为准，供给核实与失效用 Unix 秒，目录申请 at 和 reviewed 用毫秒，图片申请 at 用秒。

- 已有目录整餐读取、按供给 offset 分页和门店 cursor 分页分别处理。原提案建议默认 20。现有管理分页以 cursor 字符串和 limit 整数取页，配置、媒体与评价举报默认 20，通用账号、申请、场所和审计默认 30，上限均为 100。返回 items 数组、total、nextCursor 字符串或 null。通用页使用偏移，列表变化后从首屏重读。构造两校区共超过 200 条且一校区自身超过 200 条的样本，验首尾、空页、过期游标、跨校切换和旧待办检索。
- 新管理写入传 requestId、base、reason，响应含 traceId。基准修订按被修改对象读取。重放相同内容只生效一次，改变内容沿用同号返回 409。现有目录和媒体仍传申请 id。写超时先按原申请号查证。管理账号不能查询学生私人回执。业务更新、版本推进和成功审计须在同一事务内，中断不许留下孤立成功记录。
- 表格中的返回样例只截取必要字段。图片内容接口实际返回 JPEG。错误体为含 error 的 JSON。400 核对输入，401 清理会话，403 拒绝越权，404 回到可见列表，409 重新读差异，413 缩小内容，415 核对请求格式，429 按 Retry-After 秒退避，503 保留失败状态。原审核 HTTP 200 还须判断 result，版本冲突不能提示成功。429 故障注入属于验收目标，当前服务显式登录限流不能外推到全部路由。
- 价格以 price 元和 priceCents 整数分核对，0 到 999.99 元、至多两位小数。未知金额为 null。referencePriceCents 是参考价，当餐须核实供给状态和时效。只改价保留稳定编号、规格、场所和合法图片。基线 Web 不应默认发送两个空数组。f8ae721 使用 ingredientMode 的 omit、clear、verify 区分未提交、明确清空和重新核实，配套 ingredientProof、ingredientState、ingredientVerifiedAt 与 ingredientExpiresAt。旧端空数组、过期证据、缺失证据、并发迟到均需按新提交复验。未知配料不能作安全判断。
- 个人跳过只作用本餐。公共售罄按授权供给、营业日与餐次生效，到期看 expiresAt。重新供应须重新核价。暂停供应、窗口暂停、窗口关闭、窗口复业与当餐售罄采用不同状态。复业不恢复旧核实，逐项查推荐、替换、详情、比价、搜索及记餐。价格三态与售罄服务在独立测试库复核，保留正式轮次与联合操作待验。
- [媒体协议实现](../../server/media_changes.py)接收 photo 对象。jpeg 是标准 Base64 的非渐进 JPEG，长边不超过 2048 像素，variants 可附最多两张更小的等比缩略图，合计解码文件大小不超过 1 MiB。kind 为本店实拍，author 为 1–32 字署名，license 为作者授权，consent 必须为 true。capturedAt 不晚于服务时钟，validUntil 需在未来且相距不超过 366 天。只在本人授权后上传，清除定位等元数据，核验原图与每张变体，禁止同名串图。未审核预览仅限授权读者。举报不带照片。已撤销授权的资产不可借恢复重新绑定。

## 同一业务的隔离复测

[Web 测试说明](../console/testing.md)的命令针对当前原型。先在 console 目录按锁文件安装依赖。运行 `npm run test:e2e` 会由 [Playwright 配置](../../console/playwright.config.ts)启动 Web 模拟和单独 Python 实验服务。手工复现可在该目录分别运行 `python lab.py`、`npm run lab`。停止两个前台进程后，退出临时库上下文。重新启动创建新实验库。禁止在联合验收时再启动另一套独立造数服务。

[Web 实验服务](../../console/lab.py)使用本地 18765 端口的临时 SQLite，[Android 隔离工具](../../tools/client_lab.py)另建 HTTPS 临时服务。两者即使都采用固定七菜和午餐时钟，也不能证明同一笔业务。联合复核应另记统一启动、建库、造数、重置、停止与迁移回退命令。保留默认演示隔离，只允许实验代理指向同一 Python 应用、同一临时库和固定时钟。准备学生、同校两位维护者、异校维护者、账号管理员、停用账号。仅使用本轮创建的临时设备和转发，停止时仅撤销本轮资源。

1. 登记服务与 Web 提交、APK SHA256、验证轮次、设备规格、业务日、校区、餐次与三版本。确认两端看到同一供给 ID、修订和金额。
2. 学生在 APK 上按 10 元记餐，再提交 11 元纠错。浏览器核对同一申请 ID、证据、旧值和申请值。采纳前另一端仍读 1000 分，异人采纳后该供给为 1100 分，历史仍 1000 分，目录版本只增加一次。独立核对媒体、配置与供给修订、审计事件及另一校区。
3. 分别验证驳回、连点重放、断流后查原号、自审、越区、过餐、并发先改至 14 元和迟到的 11 元申请。再做撤图、售罄恢复、配置双人发布回退和撤权。页面已打开或请求已在途时同样验证拒绝。
4. P2 仅预约内部适配和隔离模拟。个人确认和逐项公共贡献要分别授权，私人草稿、订单和原图不进管理审核。未识别项不自动下架。管理权限不能代替本人同意、同校认证或平台许可。按[外接清单](../next/P2外部接口.md)单列真实依赖。
5. PR 与合并后复验分别记服务、Web 和 APK 版本，启动入口、脱敏证据、迁移回退、责任端及未接项。在干净 main 重跑一次手机提交、浏览器审核、手机刷新、旧账不变。未完成真实联调时保持相关 Web 主项开放。

## 每轮更新

运行 `python tools/web_contract_table.py` 核对全部映射，`python tools/web_contract_table.py --id PRICE` 查看单行，`python tools/test_web_contract_table.py -v` 验证漏项与误报拦截。以上只检查表格，不执行 HTTP。CSV 的测试命令区分现有邻近回归与提案核对。未实现路由的服务契约用例仍需由对应级别补齐。

每轮保留上一版记录和失败证据，按实际受测提交更新对应行，逐项记录成功、空数据、拒绝、冲突、超时、限流和服务异常。三个实测栏分别使用 NOT_RUN、FAIL、BLOCKED 或 PASS。已执行时在实测证据栏分开写“服务实测=相对证据路径”“Web模拟=相对证据路径”“跨端实测=相对证据路径”。模拟、单端测试与真实联合操作不得互相顶替。证据只留脱敏索引，禁止提交令牌、认证材料、个人记录、原始数据库和设备隐私截图。

## P0 R02

冻结服务 `ee82524`。本轮改动和验收记录见[分级复测](../reviews/P0-R02.md)。Web 端以 `ae2d083` 为对照，页面开发由协作者负责。本轮只做 P0 共享接口和 Android，网页模拟、浏览器同库联测均未执行。下列命令在仓库根目录运行，仅使用临时数据库或本机回环。

| 影响范围 | 本轮变化 | 证据与使用条件 |
| --- | --- | --- |
| OFFER、SELECT、COMPARE、DIRECTORY、MEALS | 同一秒内核价与配置回退曾把 60 秒有效期延长至 10800 秒。修复 `c14c09a` 后，原报价到期后不可选、不可比较差额、不可记餐。重新核价不续期旧配料 | [#1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1#issuecomment-7926686006)。`python -m unittest discover -s server -p test_supply_boundaries.py -v` 修前 7 项中 5 项失败，修后全过。报价过期且目录版本已经重读时，记餐返回 409 和 no_longer_eligible，旧请求版本返回 409 和 changed，不写账本或成功回执 |
| PRICE、DECIDE、SOLD | 申请时不新增参数。采纳时服务记录核实所在版本，配料独立，售罄仍按餐次。旧记录只读兼容 | `tests/offer-boundaries-green.log`、`tests/ttl-scan-green.log`、`tests/server-deadline.log`。同秒重新核实有效，已取消的未来预约不生效。审核端无须推算剩余时长，直接按详情时间戳和状态显示 |
| MEDIA、REPORT | 路由和字段不变。Android 必须检查整数版本和图像尺寸，授权有效期为整数秒。到期自动刷新受阻期间停止展示和举报，不能将原举报转换为上传 | [#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45#issuecomment-7926895156)。`gradlew.bat --offline testDebugUnitTest --tests "*PhotoExpiryTest" --tests "*PhotoContributionTest"`。错误类型与静置过期均有离线复现，实装延迟响应待验 |
| PLACE-RATE、OFFER-RATE 及各自撤回 | [#60](https://github.com/caizifeng06-lab/campus-bites-android/issues/60#issuecomment-7926810805)。Android `784ad7b` 收到 409 changed 后锁住旧稿。必须成功重读有效首页，翻页结果或读取失败都不能放行 | `gradlew.bat --offline testDebugUnitTest --tests "*OfferReviewTest"`。冲突与未知结果分开，网络中断可保留原请求重试。复测记录 `tests/android-joined.log`。Web 不可代理个人评价 |

`python tools/test_handoff_tls.py -v` 和 `python tools/web_contract_table.py` 分别验证 HTTPS 调用与文档映射。冻结版服务 265 项通过，边界修复后 272 项通过。交接表中的服务 PASS 仅限逐行所列专项，未覆盖的故障类型和同库联测仍按原列追踪。

## P0 R03

候选源码 `d41f4db`，网页对照 `ae2d083`。与 [上轮](#p0-r02) 交接的服务修复相比，方法、鉴权、单位、响应字段和兼容性未变。[本轮体验记录](../reviews/P0-R03.md) 单列设备证据，原始日志只保存在隔离目录。审核页面由协作者负责。

| 操作及关联项 | 本轮复验 | 证据与限制 |
| --- | --- | --- |
| [同秒回退与核价 #1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1#issuecomment-7926686006) | 报价在第 59 秒持最新修订可用，第 60 秒起过期。过期页游标和确认请求均返回 409，严格筛选不再选入。旧餐价格为 0 分，和未知价分开 | `python -m unittest discover -s server -v` 共 272 项，含 7 项 test_supply_boundaries。对照 tests/server.log。这组使用服务层隔离测试，未操作管理网页 |
| [门店与图片治理 #45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45) | 临时 HTTPS 实测 14 条表内入口。差价为 −50 分，无结果列表为空，limit=101 返回 400。举报受理后仍可取图，异人确认下架后旧图 404，同名对照图不变 | `python tools/test_handoff_tls.py -v` 见 tests/handoff-contract.log。仅本机临时库，无正式数据 |
| [接口交接 #40](https://github.com/caizifeng06-lab/campus-bites-android/issues/40) | `python tools/web_contract_table.py` 核对 87 条映射和 11 项提案，其中 P0 的 54 行按各自证据追踪 | tests/handoff-table.log 为索引检查。每一行仍需按差异表区分业务测试、网页模拟、浏览器与手机共库实测。后两项未在本轮执行 |
