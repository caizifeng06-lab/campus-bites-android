# P1 服务调用与复测索引

本页按用户故事的执行顺序说明调用方式。[管理交接表](web-api.csv)的 P1 行保留了原提案、旧路径、当前请求字段、响应片段、权限及尚未实测的条件。P0 的调用边界见[历史对照](web-api.md)。

下文路径都相对于隔离服务根地址。除公开选餐外，下列个人读写需要本人的有效会话。勿将房间码、分享码、口味、历史、完整请求或账号写入交接材料。金额 `priceCents` 用分，未知金额保留 `null`，预算参数用整数元。营业日、餐次和有效期以校区服务时钟为准。菜单三版本指 `catalog_version`、`media_version` 和 `config_version`，与个人账本、清单、房间等各自的版本分开。

## [US11 探索](https://github.com/caizifeng06-lab/campus-bites-android/issues/11) 与 [US20 口语](https://github.com/caizifeng06-lab/campus-bites-android/issues/20)

服务见 [ranking.py](../../server/ranking.py) 和 [ledger.py](../../server/ledger.py)，提交 `088337b`。选餐交互另见 `eecba9f`、`e159584`。

1. 在 `POST /v2/selection` 的校区、日期、餐次和本餐约束上加 `explore=true`。可指定有证据的口味 `lockTag`、参照供给 UUID `anchor`，以及本餐跳过的供给 `skipped`。读 `exploration.samples` 与 `items[].factors`。近 30 日只认确认吃过的记录，冷启动或窗口未知时不能声称发现新窗口。预算、过敏与忌口照常生效。
2. 口语由 Android 的 `SpokenRules.kt` 本地解析。用户确认后沿用选餐请求，传 `budget`、`strict`、`exclude`、`avoidCategories`、`softLikes` 等结构化条件。避开昨天吃过的菜用 `yesterday`，避开昨天去过的地点用 `yesterdayPlace`。后者需要本人历史，未知地点数读 `effective.unknownYesterdayPlaces`。不上传口语原文，不调用外部模型。
3. 选定时 `POST /v2/me/history`，外层 `requestId`、`base`、`data`，内层 `day`、`period`、`ids`、`chosen`、`context`。保留原条件和菜单版本供重新校验。本人历史中的 `exploration` 随该次选择保存。选定不会写入就餐记录。

## [US13 报表](https://github.com/caizifeng06-lab/campus-bites-android/issues/13)

服务见 [ledger.py](../../server/ledger.py)，提交 `81087eb`。

- `GET /v2/me/orders` 读本人手录订单。向同一路径 POST 时使用账本外层 `requestId`、`base`、`data`。新增传 `source="手录订单"` 和手填餐次字段，日期未知传空串。改日传 `id`、`day`，删除传 `id`、`delete=true`。同号同内容重试查原回执。
- `GET /v2/me/report?range=last7` 支持 `all`、`week`、`month`、`last7`、`last30`、`unknown`。可按 day、period、category、rating、source、note、action、offer 精确筛选，name、location 为包含匹配。读取 `report.ordered` 和 `orders` 查看下单，`count` 和 `meals` 查看就餐。就餐金额及缺价数分别为 `priceCents`、`unpriced`，另有 `undated`、`liked`、`feedback`、`groups`。手录订单不会增加吃过次数。
- 两条就餐仅当除 `id`、`at` 外字段一致才允许合并。向 `POST /v2/me/meals` 的 `data` 传保留的 `id` 与要并入的 `merge`。撤销用 `POST /v2/me/undo`，新请求的 `data.target` 指向原请求号。

## [US14 清单](https://github.com/caizifeng06-lab/campus-bites-android/issues/14) 与 [US15 计划](https://github.com/caizifeng06-lab/campus-bites-android/issues/15)

服务见 [collections_api.py](../../server/collections_api.py)，提交 `6d47894`、`74bde76`、`534c1b4`。以下后缀接在 `/v2/lists` 或 `/v2/plans` 后。无后缀时 GET 本人目录。其余均用 POST 的 JSON 正文，不带查询参数。save、delete、share、copy、revoke 另传 UUID `requestId`。同人同号不同内容返回 409。

| 操作 | 调用方式与校验 |
| --- | --- |
| options、read | options 可传 q、kind、favorite、offset 和 scope，每次至多 24 个选项。read 传 id 和可选 scope。scope 是本人的当前选餐条件，不带菜单版本，读取时按最新供给重查可用性。 |
| save、delete | 新建用 baseRevision=0 和 document，编辑要带 id 和当前修订，删除传 id 和 baseRevision。标题最长 32 字，指定 campus。清单 entries 最多 60 项，每项传 kind、id 及可选 note。kind 取 offer、window 或 place，备注最长 120 字。 |
| 仅计划 generate、check | 传 document 和可选 scope。计划含 day、slots，可选 dayBudget、sourceListId、placeId。每餐要有 period，可设 budget、locked，手填 manual 和供给 offer 互斥。读 available、totalCents、slots[].reason。生成和检查均不保存，用 save 确认。锁定项须先解锁再替换，不自动记餐。 |
| preview、share | 先传 id、baseRevision、days（1、3、7、30）。清单须另传从 0 起的 selected 和 notes 下标数组，备注仅能来自选中条目。计划只公开允许的餐次内容，去除个人预算、来源清单和锁定状态。核对 document 后，以原参数和 previewHash 发起分享，取得 code 和 expiresAt。 |
| open、copy、revoke | 接收人传 code，可选 scope。打开不会复制，复制后产生本人的独立条目。原作者以 id 和 code 撤回。过期或撤回后再开返回 410，已复制的副本保留。 |

## [US19 共同食堂](https://github.com/caizifeng06-lab/campus-bites-android/issues/19) 与 [US16 热度](https://github.com/caizifeng06-lab/campus-bites-android/issues/16)

服务见 [companions.py](../../server/companions.py)，提交 `e184825`。两组路径均用 POST JSON，参数不进 URL。另见[共同食堂和窗口热度复核](../reviews/P1-room.md)。

- `/v2/rooms/preview` 接收带三版本的个人 `context`，返回 5 分钟有效的 `ticket`。在同一前缀下，create 传 ticket、placeIds 和 capacity（2–6 人），join 传 ticket、placeIds 和 8 位 code。地点必须是该账号预览过且当前仍可选的编号。每人只能有一个活动房间。
- resume 传空对象，poll 传 code。update、propose、confirm、reject、leave、cancel 均带 code 和 version。更新另传 ticket、placeIds，提议另传 placeId。提议不代签，需各自确认。冲突后重读，失联 180 秒退出，发起人失联或 15 分钟到期结束。失效在请求时判定。
- 状态包括 waiting、ready、empty、proposed、agreed、changed、closed。服务先求所有人的合规地点交集，优先使各人最佳分中的最低分更高，再比较总分和稳定地点编号。每人只能读到自己的 `places[].items`，每店至多三道。失效或成员变动后重新确认。
- `/v2/heat/settings` 传空对象，consent 传 views、meals、version。两项默认关闭，关闭后清除对应统计，重新同意不回填。授权浏览后 visit 传 campus、offer、version。就餐采集仅随当日当前餐次新的推荐记餐事务发生，手填、粘贴、手录订单、重放均不增加次数。删除就餐后移除相应样本。
- `/v2/heat/read` 传 campus 和可选 placeId。每个真实窗口分别统计近 24 小时浏览人数 `views24h` 和当日确认就餐人数 `consentedToday`。两项分别按账号去重，低于 5 人返回 null。显示分层需试点校准，不推算排队或营业情况。

## US31 管理交接

关联 [#41](https://github.com/caizifeng06-lab/campus-bites-android/issues/41)、[#42](https://github.com/caizifeng06-lab/campus-bites-android/issues/42)、[#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45)、[#57](https://github.com/caizifeng06-lab/campus-bites-android/issues/57)、[#58](https://github.com/caizifeng06-lab/campus-bites-android/issues/58)。下面按 CSV 编号分组。除标明 v1 的操作外，路径相对于 `/v2/admin/`。统一入口见 [admin_api.py](../../server/admin_api.py) 的 `route`，基线 `a2cbb6f`。

- **SESSION、USERS、ACCESS**。先 GET session，核对 role、scopes、permissions、expires、authRevision。会话须有效，账号启用且维护者有校区。当前按校区授权维护功能，尚未分拆为逐项授权。账号查询 GET users 和授权 POST users/{uid}/access 另需专门的账号管理权限。修改者不能修改自己或其他账号管理员。基准取目标账号 revision，成功后目标会话失效。
- **SUMMARY、HEAT、QUEUE、QUEUE-ONE**。GET summary 带 campus，可选 day、period、placeId。total、verified、missingImages 为对应菜单统计，pending 为该校区待审申请总数。窗口样本从 heat.items 读取，遵循当前服务时钟和热度隐私阈值。GET changes 查校区申请，GET changes/{id} 对比申请原值、申请新值与 current，结合 mine、canReview 控制入口。
- **VENUES、VENUE-PREVIEW、VENUE-CHANGE、VENUE-REVIEW**。见 [admin_venues.py](../../server/admin_venues.py)，修正至 `534c1b4`。GET venues 支持 campus、place、floor、window、dish、spec、offer 七层，按 nodeType、parentId 和 catalog_version 查询。先 POST venue-changes/preview，核对 diff、requiresVerification、withdrawMedia。再 POST venue-changes，另一个同校维护者 POST venue-changes/{id}/review。base 使用原目录版本。查询申请用 GET venue-changes，带 campus 和可选 state（pending、approved、rejected）。同名窗口迁移冲突返回 409，不可吞并旧父级。
- **ADMIN-SOLD、LINK**。仍由 `POST /v1/changes` 和 `POST /v1/changes/{id}/review` 申请及异人审核。售罄和重新供应按校区、日期、餐次与供给修订处理，复供须复核价格。[价格和配料说明](supply-contract.md)区分两类证据时限。改价需检查 result，HTTP 200 也可能为版本冲突。联调时对照同一申请号、版本、刷新后的供给和既有成交快照。
- **ADMIN-MEDIA、ADMIN-ACTION、REVIEW-REPORTS**。见 [admin_media.py](../../server/admin_media.py)，修正至 `2f4dc79`。GET media 按授权状态与申请状态区分待办，操作仅取 actions。POST media/{id}/actions 传 offerId、assetRevision、base（media_version）和 action（approve、reject、withdraw、revoke）。区分撤下绑定与撤销资产许可。同图其他举报人也要回避。GET review-reports 按目标筛选，区分举报 status 和评价 reviewState，不向管理列表传图像正文、评论、申诉或自由文本。
- **EFFECTIVE、DRAFTS、DRAFT-ONE、CONFIG-PREVIEW、CONFIG-SAVE、CONFIG-CANCEL、CONFIG-REVIEW、CONFIG-HISTORY**。见 [admin_config.py](../../server/admin_config.py)。GET config 带 campus，按 editable 编辑。POST config/preview 试算 patch 或 restoreVersion，二选一，历史版本须曾生效。POST config/drafts 保存，base 取校区当前 config_version，starts、ends 为 Unix 秒。GET config/drafts 和 config/drafts/{id} 分别取列表、单件。撤回或审核 POST config/drafts/{id}/withdraw 或 review，此时 base 改用待审草稿 revision，审核另传布尔 ok。仅申请人能撤回，只有其他授权维护者能审核。排期发布时 config_version 表示发布版本，effectiveVersion 表示当时实际生效版本。GET config/history 查发布历史，客户端仍走 GET /v2/bootstrap。
- **AUDIT、REVERT**。GET audit 按校区和追踪字段查询。POST audit/{id}/revert 只支持已采纳且当前修订未再变更的价格变更。base 取当前供给修订。成功返回 pending 和新 traceId，须再次异人审核才会改价。

### 冲突和恢复

实际写入用 UUID requestId、原因 reason 和对应资源 base。对 v2 管理写入，同一管理员在同一授权范围和账号修订下，以原号和原请求重试可读回原结果。请求变化会返回 409。v1 申请沿用申请 id，审核按原申请查结果。不要在超时后直接另造请求号。缺参数或类型错误按 400 处理，401 清会话，403 清无权内容，404 停止操作，409 重新拉取版本和差异。

配置、媒体、评价举报列表默认每页 20，游标绑定快照。账号、申请、地点、审计列表默认每页 30，使用偏移游标，不能保证并发修改期间的快照一致。limit 均取 1–100。按 nextCursor 翻页，null 时结束。切换校区、筛选或发生冲突后从第一页重读。

## 隔离复测

下表记录服务代码 `534c1b4` 的本地开发专项。该次共 74 项通过，使用临时库、直接调用和进程内 WSGI。各行按套件汇总，不将共享用例按接口重复累计。CSV 的「服务实测」仅指对应专项。没有据此认定所有错误分支、真实 HTTP 网络、Android 界面或浏览器通过。

| 套件 | 项数 | 断言覆盖示例 |
| --- | ---: | --- |
| [test_exploration.py](../../server/test_exploration.py) | 5 | 冷启动、30 日边界、锁味、确认仍执行硬限制、选择与就餐分离。口语解析器另测 |
| [test_report_orders.py](../../server/test_report_orders.py) | 2 | 独立订单、补日、隔离、合并、撤销 |
| [test_collections_api.py](../../server/test_collections_api.py) | 12 | 所有权、分享预览、过期、复制后独立、重查可用性、计划锁定 |
| [test_companions.py](../../server/test_companions.py) | 9 | 多人交集、失联、重新确认、授权变化、重放、隐藏少样本 |
| [test_admin_api.py](../../server/test_admin_api.py) | 3 | 直接调用 server.route，校区隔离、匿名汇总、改价与反向申请、启停和会话撤销 |
| [test_admin_venues.py](../../server/test_admin_venues.py) | 10 | 层级预览、审核、迁移冲突。修复前同名窗口移层申请返回 200，修复后拒绝为 409 |
| [test_admin_media.py](../../server/test_admin_media.py) | 10 | 同图多举报人回避、撤图与撤权、跨校拒绝、脱敏 |
| [test_admin_config.py](../../server/test_admin_config.py) | 10 | 配置白名单、异人审核、授权撤销、过期、排期与历史恢复 |
| [test_supply.py](../../server/test_supply.py) | 13 | 公共售罄、个人跳过、复供、跨餐时效与核价 |

在仓库根目录的 PowerShell 中执行以下命令。任一套件失败即停止，本页仅作为结果和复跑索引。

```powershell
foreach ($suite in @('test_exploration.py','test_report_orders.py','test_collections_api.py','test_companions.py','test_admin*.py','test_supply.py')) {
    python -B -m unittest discover -s server -p "$suite" -v
    if ($LASTEXITCODE -ne 0) { throw $suite }
}
python -B tools/web_contract_table.py
python -B tools/test_web_contract_table.py -q
```

[本期跨端记录](../reviews/P1-integration.md)另列 LINK 改价链路。管理端页面由另一工作流负责。网页模拟、同笔跨端、超时、429 与 5xx 注入需分别保留实测证据，当前结果以 CSV 的独立状态列为准。未证实各路径具有限流或 Retry-After。开发专项不计入正式轮次、真人试点或上线。
