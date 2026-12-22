# US25 与 US26 分店和菜品公开评价服务

[门店评价 #59](https://github.com/caizifeng06-lab/campus-bites-android/issues/59) · [用户故事](../course/用户故事与验收.md#us25) · [评分规则](../next/03-技术实现与验收约束.md) · [服务测试](../../server/test_reviews.py) · [目录投影测试](../../server/test_rating_projection.py)

前四节记录 US25 分店直接评分，目标为 `place` 和稳定 `placeId`。同名门店、不同校区分别累计。调价、换图或改名不重算身份，经营主体实质变化需要另建身份。历史条目的评价与今天能否供应分开判断。评论与个人口味、餐次、私密反馈分表，允许只给星，不以先记餐为条件。第五节起说明 [US26 菜品评价 #60](https://github.com/caizifeng06-lab/campus-bites-android/issues/60)、本人列表和旧版升级。

## 1. 从店页查看评价

`GET /v2/reviews/place/{placeId}?sort=recent&limit=20` 支持游客查询。登录用户携带 `Authorization: Bearer <会话>` 可额外读回本人状态。过期会话返回 401。公开接口不含账号、作者 UID、餐次号、订单、私人档案、审核人员标识或会话。所有响应禁止缓存。

| 字段 | 读法 |
|---|---|
| `target` | `kind=place`、`id`、`name`、`campus`、`branchHint`。同校同名优先提示至多两个本餐已核实窗口，无有效窗口则显示“目录菜品”及最多两个本店目录菜名。无菜可列时只显示分店编号。其他门店提示为空串 |
| `summary` | 本店公开有效评价的汇总，同步用于目录和店卡的 `ratingSummary`。同校同名才附 `branchCode`，使用去掉连字符后的分店号末六位大写字符。若有碰撞，同组一起向左延长直至可区分。目录按校区批量核对，在单店查询或翻页后保持一致。提交始终使用完整目标号 |
| `items` | 可见短评列表。每行包含评价 `id`、`revision`、`stars`、`tags`、`comment`、毫秒时间 `at`、`status=visible`、`selfReported`、`mine` 与 `canReport` |
| `mine` | 无会话或从未评价时为 `null`。已评价者返回本人当前条目及 `canEdit`、`canAppeal`、`reason`。本人撤回后保留修订、清空正文，`stars=null`，再次发布须使用此修订 |
| `tags` | 本对象可用标签字典，字符串数组。页面应从响应读取，可选至多 3 个不重复标签 |
| `next` | 下一页游标，空串为末页。翻页沿用同一排序及页大小。409 `stale_cursor` 时丢弃已拼接旧页，从首屏刷新 |
| `rating_version` | 独立评价版本，初始为 1。成功写入评价、举报、申诉或审核时推进，重复请求不推进。目录、图片和配置版本仍各自独立。读取同时返回 `schema_version`、`config_version`、`catalog_version`、`media_version`、`campus`、`day` 和 `server_time` |

排序可用 `recent`、`related`、`low`。近期按发表时间倒序，同一时刻以变更序号和稳定编号区分。相关优先含正文、自报吃过、标签信息更丰富的评价。低分按星级升序，不会剔除低星。`limit` 默认为 20，允许 1 至 50。游标绑定目标、排序、页大小、评价和配置版本及趋势，不能跨目标或跨排序拼接。

### 汇总规则

只统计当前可见修订。每个账号在同一目标最多贡献一份星级。`count=0` 时 `sample=暂无评分`，有样本但少于配置阈值时 `sample=样本少`。这两种汇总均为 `average=null`、`distribution=[]`、`tags=[]`、`trend=null`。已公开的单条评论仍可阅读。

达到阈值后 `sample=充足`。`average` 为实际星级算术均值，十进制四舍五入至一位小数。`distribution` 按 1 至 5 星返回五个数量，合计等于 `count`。`tags[]` 按频次展示 `name`、`count`、`total` 和 `kind`，其中 `total` 为全体可见评价人数，`kind` 为优点或不足。`trend` 仅在最近和前一等长窗口都达到阈值时返回 `recent`、`previous`、`recentCount`、`previousCount`、`days`。即使没有新提交，时间推移也能改变趋势。

`reviews.version(conn)` 返回评价版本。`reviews.summary(conn,"place",placeId)` 和 `reviews.summaries(conn,"place",ids)` 分别读取单店汇总与以店号为键的批量汇总。`reviews.deviations(conn,"place",ids)` 仅供内部排序使用，返回平滑分相对同校同类先验的偏差。低样本或无先验时返回零。公开均值与排序信号分别处理。

合成样本 5、5、4、4、2 的公开均分为 4.0，分布为 `[0,1,0,2,2]`。另一同校分店五人各 3 星时，全校同类先验为 3.5。取先验权重 10，平滑分为 `(20 + 10 × 3.5) / 15 ≈ 3.67`。末位把 2 改成 5 时公开均分变为 4.6，人数仍为 5。撤回后剩 4 人，汇总不再显示均分且重排贡献归零。另一校区票数不进入该先验。

## 2. 自愿发布、修改与撤回

`PUT /v2/reviews/place/{placeId}` 只允许登录学生提交本人评价。`requestId` 使用小写带连字符的 UUID，首次 `baseRevision=0`。编辑时填写刚刚读回的本人修订。星级为整数 1 至 5。`comment` 选填，最多 120 字符，支持换行，禁止尖括号、网址和控制字符。以下内容为合成示例。

```json
{
  "requestId": "da84559d-7d08-459d-a3a8-74df7c106528",
  "baseRevision": 0,
  "stars": 4,
  "tags": ["出品稳定", "环境好"],
  "comment": "午餐出品稳定，取餐方便。"
}
```

`DELETE /v2/reviews/place/{placeId}` 使用新的 `requestId` 和当前 `baseRevision`，不带其他字段。撤回后其他人和汇总均看不到这条记录。即使正待审核，作者也可以撤回。本人重发沿用原评价号，修订递增。

成功写入统一返回 `id`、`revision`、`status`、`replay`、`rating_version`。写后重新查询目标，使用最新 `mine` 继续操作。同号同方法同目标同正文在当前修订下重放不再写入。同号不同内容返回 409 `request_id_reused`，版本过期或旧写重试不得覆盖新修订。超时后先查询本人状态，再按原请求号和原正文决定是否重试。

### 自报吃过的边界

在本人 `GET /v2/me` 和 `GET /v2/me/meals` 响应中，有真实供给关联的餐次只读投影当前 `placeId`，手填、粘贴、未知供给均不推断地点。投影不写入消费快照、回执和撤销内容。

如本人勾选“自报吃过”，PUT 可附 `mealId`。服务核对该记录属于本人、关联真实供给且供给从属于目标分店。身份不符、手填或跨店时统一返回 404 `unknown_meal`。评价只保留发布时的布尔声明，不返回餐次号、反馈字段或就餐轨迹。未勾选就不传此字段，编辑按本次选择重新确定。该标记不代表平台验单，也不会自动写入个人口味或记餐账本。

## 3. 举报、复核与申诉

所有 POST 都携带 `requestId` 和正在处理的评价 `baseRevision`。除上述两项外，各接口还接收以下字段。

| 路径 | 字段与结果 |
|---|---|
| `POST /v2/reviews/{reviewId}/report` | 学生举报别人的可见评价。`reason` 仅取“隐私”或“辱骂”。同一人对同一修订只能举报一次。举报不会自动隐藏或修改作者修订 |
| `POST /v2/reviews/{reviewId}/appeal` | 仅被隐藏的作者可以申诉，`reason` 为 1 至 120 字符的说明。状态变为 `appealed`，等待另一位维护者处理 |
| `POST /v2/reviews/{reviewId}/decide` | 仅同校区获授权的维护者，传 `action` 和 1 至 120 字符的 `reason`。应使用队列返回的允许动作。审核后修订递增，报告处置与新状态一同提交 |

`GET /v2/reviews/queue?campus=粤海` 返回 `campus`、`items`、`next`、`rating_version`，同样支持 `limit` 和 `cursor`。每行包含待处理条目、`target`、`reason`、`appeal`、`actions`。评价作者、曾举报此条目的人员均回避。原隐藏决定人不能处理本次申诉。即使事后取得维护者权限也不例外。撤权后旧会话不能继续访问队列或执行决定。

| 待处理状态 | 允许操作 |
|---|---|
| `pending` | `approve` 通过，`hide` 隐藏。疑似辱骂、隐私、短时异常增量及需要复查的重编内容先进入待审，审核前不计数 |
| `visible` 且有举报 | `dismiss` 驳回举报，或有违规短评时 `hide`。只有星级和固定标签的普通评价只能驳回举报。不得仅因打分低而隐藏 |
| `appealed` | `restore` 恢复公开且只计一次，`reject` 驳回并保持隐藏。申诉时不可直接编辑，但作者可以撤回 |

`pending`、`hidden`、`appealed`、`withdrawn` 均不计入汇总。公开文字使用规则筛查，仍需人工审核举报，不能据此保证识别所有隐私表达。维护者应避免在处理理由中重复任何联系方式或真实身份。

### 可配置阈值与错误

| 校区配置 | 初值 | 含义 |
|---|---:|---|
| `reviewMinCount` | 5 | 汇总与趋势每期最低样本数 |
| `reviewTrendDays` | 30 | 单个趋势窗口天数 |
| `reviewPriorWeight` | 10 | 同校同类先验权重 |
| `reviewRateLimit` | 10 | 账号一分钟内允许的成功写入次数。重复重放不占额外额度 |
| `reviewBurstLimit` | 20 | 同一目标一分钟内的新增阈值，超出时转入待审，等待时间与编辑不能自动解除 |

无效字段返回 400，包括 `bad_stars`、`bad_tags`、`bad_comment`、`bad_review`、`bad_report` 和 `bad_query`。401 要重新登录，403 `forbidden` 表示越权或需回避，404 表示目标、评价或可核对的本人记录不存在。409 `changed`、`invalid_state`、`already_reported` 或 `stale_cursor` 时重新读取状态。429 `try_later` 按 `Retry-After` 等待。503 存储故障时不要假定写入成功。

## 4. 存储、回退与本批实测

`server.initialize` 在原始建表事务内幂等建立 `review_head`、`reviews`、`review_revisions`、`review_reports`、`review_decisions` 和 `review_requests`。分店外键关联 `menu_places`，作者与目标的组合唯一。未导入任何个人反馈或历史评分。审核审计保留变更前后的修订与决定，撤回会停止公开展示，操作历史仍限服务内部使用。按需聚合可见明细生成分布、趋势和均分，无额外异步缓存。

隔离验证时先为现有临时快照保留一份副本，运行正常初始化，再核对旧目录与个人账本版本。测试在审核事务的最后一步注入存储故障，确认队列、决定记录和版本都保持原状。回退应暂停评价写入，保留评价表及审计记录，回到不消费新增投影的兼容版本。禁止把旧库覆盖到已有后续写入的实例上。未进行生产迁移、部署或恢复。

在仓库根目录运行下列开发测试。用例自行创建临时 SQLite、合成用户和隔离会话，不需要提供账号、密码或数据库地址。

```powershell
python -m unittest discover -s server -p test_reviews.py -v
python -m unittest discover -s server -p test_rating_projection.py -v
python -m unittest discover -s server -v
```

本批日志保留在受控测试目录，文件名前缀为 `us25-reviews-`。下表为脱敏证据索引。

| 日志后缀 | 验收编号和实见 |
|---|---|
| `01-red.log`、`02-meal-red.log` → `04-read.log` | US25-01 至 04。原游客读取为 401，登录调用 404，旧餐次缺少稳定分店号。接入后首批 6 项通过 |
| `05-edges-red.log` → `06-edges.log` | US25-02、04。异常增量等一分钟再编辑会绕过待审，纯星级举报能触发隐藏，趋势过期旧游标仍获 200。修复后 12 项通过 |
| `08-moderation-red.log` → `09-moderation.log` | US25-01、04。原举报人变更角色后可能复核自己的申诉案件，多行短评被拒绝。修复后 15 项通过，覆盖旧令牌撤权、并发决定、故障回滚 |
| `11-branch-red.log`、`12-code-red.log` → `13-branch.log` | US25-01、03。双机发现同校同名店无法辨认，接口缺少分店提示。加入窗口、目录菜品和短码区分后 17 项通过，包括短码碰撞处理与五人改分、撤回 |
| `14-projection.log` → `15-projection.log` | US25-01 至 04。原目录同名全等断言未覆盖新增分店编号。提取新字段单独检验两店编号不同及详情一致，其余字段保持原精确断言，10 项通过 |
| `16-suite.log` | 临时数据库全服务回归 243/243 通过，含上述 17 项评价和 10 项投影专项 |

此处仅为 US25 的服务端开发记录。双机安装、实际截图、体验结论、真人试点及正式主线轮次需要独立证据。

## 5. 菜品独立评价与我的评价

| 请求 | 与分店接口的关系 |
|---|---|
| `GET /v2/reviews/offer/{offerId}` | 游客可读，登录后可看 `mine`。支持 `sort=recent/related/low`、`cursor`、`limit`。汇总字段及小样本规则沿用第一节 |
| `PUT /v2/reviews/offer/{offerId}` | 学生按当前供给独立打星或修改。正文包括 `requestId`、`baseRevision`、`stars` 和可选 `tags`、`comment`、`mealId`。首次基准为 0，省略标签、短评或关联表示本次不提交该信息 |
| `DELETE /v2/reviews/offer/{offerId}` | 仅作者按当前修订撤回，正文仅 `requestId` 和 `baseRevision`。再次发布要查回本人撤回后的当前修订 |
| `GET /v2/reviews/mine?campus=粤海` | 仅已登录学生本人。校区必填，`kind=place` 或 `kind=offer` 可选，省略时同时返回两类。支持 `limit`、`cursor`。不能指定作者、用户号或其他个人身份 |
| `POST /v2/reviews/{reviewId}/report`、`/appeal`、`/decide` | 继续使用评价号，动作、证据和复核权限沿用第三节。服务从评价外键解析真实对象和所属校区 |
| `GET /v2/reviews/queue?campus=粤海` | 同一校区内同时处理门店和菜品。按 `items[].target.kind` 区分，菜品包含分店、窗口与规格。不得用店铺权限去访问私人账本或代他人修改评价 |

### 核对真实目标

菜品页的 `target` 至少包含下列字段。示例为虚构对象，名称和价格都不参与定位。

```json
{
  "kind": "offer",
  "id": "00000000-0000-4000-8000-000000000001",
  "name": "番茄滑蛋饭",
  "campus": "粤海",
  "placeId": "00000000-0000-4000-8000-000000000081",
  "place": "一食堂",
  "stall": "03 号窗口",
  "windowId": "00000000-0000-4000-8000-000000000082",
  "spec": "份",
  "branchHint": ""
}
```

`id` 是供给号，`placeId` 是实际所属分店。`branchHint` 和店页同源。同校同名时按本分店窗口、目录菜品及短编号区分。历史资料仅有楼层、窗口标识含糊或周边商家不适用校内窗口时，`windowId` 返回 `null`。不能借同名菜、同一窗口或同一分店另一份规格合并评分。已确认的旧供给即使本餐待核实也能被评价，评分不会改变供给状态。改价保留原评价号。更换菜品应创建新供给号。

菜品标签取自该目标的 `tags` 字典，覆盖味道、油辣、口感、分量和性价比。不接收服务、环境等门店标签。每次最多 3 个不重复标签。学生无需记餐即可评级。自愿关联 `mealId` 时，除了验证同一账号，还必须精确匹配同一 `offerId`。同店另一窗口或规格也会返回 404 `unknown_meal`。公开层只显示自报标志。消费时价格、偏好和反馈不会进入评价，一次公开写入也不会改动私人账本版本。

### 个人列表与并发

本人查询返回 `campus`、`rating_version`、`items`、`next`。每项在第一节本人状态基础上带 `target`、`mine=true`、`canReport=false`。按最后一次变更倒序，包含公开、待审、已隐藏和申诉中四种状态。撤回内容不再出现在列表，在对应店或菜的 `GET.mine` 可读取当前修订号。更换账号、改变校区或对象类型后必须重新加载第一页。失效游标返回 409 `stale_cursor`。

个人评价修订、评价总版本和供给修订各有用途。写入 `baseRevision` 取当前账号在该目标的评价修订。`rating_version` 用于识别评价集合更新，不能用它代替本人基准。账户在两个会话中并发改同一修订时，只接受一项。另一端收到 409 后重新读取，不自动覆盖。请求号在本人范围校验方法、完整对象路径和内容，相同 UUID 不能跨店和菜复用。

### 两种汇总与重排

- 菜品读取使用 `reviews.summary(conn,"offer",offerId)`。批量调用为 `reviews.summaries(conn,"offer",ids)`。店卡的 `ratingSummary` 为分店直评。菜品卡的 `ratingSummary` 为该供给评分，`placeRatingSummary` 为所属分店直评。店分不会随单个菜品的星级、举报、改分或撤回而改变。
- `reviews.deviations(conn,"offer",ids)` 只以同校可见供给评分计算先验。分店直评和其他校区的分数不参与。样本不足或缺先验时偏差为零。推荐按 `reviewWeightPercent` 缩放，初始 70%，最终贡献限制在 −1 至 1。此信号仅用于已符合硬限制的菜品，店分单独展示。
- 单一账户操作频率仍按账号控制，异常增量按目标独立判定。某一菜集中新增触发待审，不会冻结同店另一规格或该店的直接评分。

## 6. 旧库升级与 US26 服务证据

启动时 `server.initialize` 在原写事务内调用 `reviews.migrate_targets`。原分店表只有 `place_id` 时，先核对旧列结构，复制原记录到带供给外键的新表。`place_id` 和 `offer_id` 必须恰好一项非空，并分别约束每位作者只有一条当前记录。保留评价主键、审核与举报记录、修订历史、请求摘要、评价版本、原索引和触发器。应用原外键始终开启，仅在替换父表期间延迟检验，逐项核验 `PRAGMA foreign_key_check` 后恢复即时约束。重复启动不会多导入一份。

隔离复验先写入旧结构的可见店评、举报和处置、已撤回店评及同号回执，再在迁移事务中断后检查原列和所有历史仍存在。重新升级并再次启动后比对原响应，再次提交旧请求仍只重放一次。尝试两种目标同时非空、同时为空或引用不存在的供给，均被数据库拒绝。完成升级后若需回退，应先停评价写入、留存完整库和版本审计。旧版程序无法完整处理菜品评价，不能直接把升级后的表作为仅含店评的旧库使用。未在真实环境执行迁移或回退。

```powershell
python -m unittest discover -s server -p test_offer_reviews.py -v
python -m unittest discover -s server -p test_offer_score.py -v
python -m unittest discover -s server -v
```

[菜品服务专项](../../server/test_offer_reviews.py)与[目录和重排专项](../../server/test_offer_score.py)使用独立临时库。隔离日志前缀为 `us26-offer-`。

| 日志后缀 | 实测记录 |
|---|---|
| `01-red.log` → `02-focus.log` | 原接口无菜品读写和升级入口，5 个断言失败，1 个错误。升级后 6 个用例通过，覆盖同名异窗异规格、历史、同店独立先验、改价、私密反馈、举报复原及旧回执 |
| `03-suite.log` | 首次全量 256 项中，目录与重排的 7 项并行开发测试尚未通过。保留此时失败结果供对照 |
| `04-edges.log` → `05-edges.log` | 新增并发及越区测试时，测试文件漏导入 JSON 库，恢复导入后 9 项通过。两独立会话竞争同一修订，一项成功、一项冲突；同号分店和供给仍各自独立 |
| `06-mine-red.log` → `07-mine.log` | 原本人列表返回 404。补入本人分页和同名分店识别后 11 项通过，覆盖跨账号、校区、类型、过时游标和撤回 |
| `08-suite.log` | 临时数据库全服务回归 261/261 通过，包含上述 11 项及目录与重排专项 7 项。没有把应用双端演练、Web 代理、正式验收或生产环境算入服务结果 |
