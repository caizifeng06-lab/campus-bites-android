# 管理接口契约与差异

适用基线 `2f1d1da`。依据 [服务入口](../../server/server.py)、[读取](../../server/public_api.py)、[审核](../../server/catalog_store.py)、[媒体](../../server/media.py) 和 [联调用例](../../console/tests/console.spec.ts)。下面的路径相对服务根。浏览器只在本机 lab 模式额外加 `/_lab`，演示站不开放这些路径。所有管理写入依赖服务端授权。未改动 `tools/contract.json`。

## 已存在并接入隔离环境

现有接口由 Python 端维护，Web 负责请求和展示，Android 负责学生请求及目录刷新。JSON 使用 UTF-8。私有请求附 `Authorization: Bearer <token>`。时间戳按字段区分，`expires` 是秒，`at/reviewed` 是毫秒。错误体含 `error`。绝不提交本地账号、会话和学生信息作为验收证据。

|请求|输入|响应字段与权限|异常与处理|
|---|---|---|---|
|POST /v1/login|user、password|user、uid、role、scopes、token、expires、revision。仅接受 maintainer 且 scopes 非空|400 字段、401 登录失败、429 限速。学生会话立即退出|
|POST /v1/logout|空对象|本人，ok|401 仍清理内存。断网提示注销状态未知|
|GET /v2/bootstrap|campus|公开。schema_version=2、campus、campuses、places、day、currentPeriod、periods、budgets、defaultBudget、tags、topN、weights、announcement、三个版本|400 校区无效，503 未就绪。不兼容时停止加载|
|GET /v1/catalog|campus、day、period 和三个版本|公开。items、version、日期及版本。单校区当餐校内供给，空时 items=[]|400 非法筛选，409 changed 重新读 bootstrap|
|GET /v2/media/{offerId}/{revision}/{sha256}|使用 media.url，校验相对路径格式|已获准公开的二进制，no-store。media 含 kind、source、author、license、terms、sha256、revision、url|404 撤回或过时，置通用缺图，禁止跨菜替换|
|GET /v1/changes|无分页参数|本人或授权校区最近 200 条 items，附 mine、canReview。Web 再按校区与餐次筛选|401 退出。缺明确权限时隐藏审核操作|
|GET /v1/changes/{id}|申请 UUID|本人或授权维护者，返回单条申请，不含列表授权标记|404 不可见。用于提交超时后确认，不替代列表授权|
|POST /v1/changes|id、operation、proof、item|学生或维护者，返回申请，初始 result=待审核|400 证据或标签错误，409 过期、重复供给、窗口停业或 ID 被复用|
|POST /v1/changes/{id}/review|ok 布尔值，reason 1–160 个可打印字符|同校区异人维护者。返回申请，必须检查 result|403 无权或本人，409 已处理。HTTP 200 也可返回版本冲突|

### 价格纠错示例

三个版本是 `catalog_version`、`media_version`、`config_version`，都来自同一次 bootstrap。目录供给键为 `id`，位置通过 `campus/placeId/place/floor/windowId/stall` 呈现，`spec` 区分规格。`windowId=null` 不能批量作用于同名窗口。`price` 为元，可空，读取并核对 `priceCents` 整数分，未知价格不能当作 0 元。客户端不能自行增加 revision。下面 UUID、日期与修订仅示例，运行时取当餐快照。

```json
{
  "id": "c99f51c0-66ab-4140-9cfd-bda2e3119aa2",
  "operation": "价格变更",
  "proof": "当餐价牌核对为11元",
  "item": {
    "id": "00000000-0000-4000-8000-000000000001", "revision": 8,
    "campus": "粤海", "place": "一食堂", "stall": "03 号窗口",
    "name": "番茄滑蛋饭", "spec": "份", "kind": "校内",
    "checked": "2026-12-21", "period": "午餐", "price": 11,
    "tags": [], "knownFree": []
  }
}
```

- 价格范围 0 至 999.99 元，最多两位小数。当前服务将供应与价格视为一次核实，空标签会清空原口味和确认不含项。原型明确提示，未知配料不得推断为安全。正式接入前由业务端确认价格单独修改是否保留已核实信息及有效期。
- 其他现有操作为新增、核实供应、重新供应、暂停供应、窗口关闭、窗口暂停、窗口复业、周边纠错。新增供给使用新 UUIDv4 和 revision=0。Web 当前只发校内申请。周边纠错不纳入校内供应。
- 申请响应含 `id/author/operation/item/proof/old/at/reviewer/reviewed/explanation/result`。author 和 reviewer 只有角色文案。列表例为 `{"items":[]}`。拒绝例为 HTTP 403 `{"error":"forbidden"}`。审核提交 `{"ok":true,"reason":"窗口价签已核实"}`，驳回传 false 并说明理由。
- 成功时 result=已采纳，取响应里新的 item.revision，再读三版本和供给。驳回与版本冲突都不能宣称发布成功。冲突例为 HTTP 200，字段 `result="版本冲突"`，必须重新看原数据。相同审核人、结论和理由可幂等重放，改变结论返回 409 already_reviewed。网络超时先按原申请 ID 查结果，禁止自动另发申请。
- 学生测试端独立调用 `POST /v2/me/meals`，带 requestId、base 和 data.offer、data.context（校区、营业日、餐次、供给修订与三版本）。随后本人 GET 验证原 priceCents。管理网页不请求 `/v2/me` 或其子路径。目录刷新与账本修订相互独立。
- 其他已有读取接口 `GET /v1/menus` 可按 q、place、stall、offset、limit 和 version 分页，`GET /v2/offers/{id}` 可取单条详情。现阶段小规模原型用整餐目录，分页在浏览器完成。待支持服务端待办筛选后再显示全量汇总。

## 未开放的接口提案

**仅供双方评审，路径和字段未冻结。** 分工建议为 Python 端负责鉴权、事务、审计与下表接口，Web @WuWingKit 负责表单、契约测试与状态处理，Android 端负责订阅同一版目录、媒体和策略。避免另建用户库、菜单库或在网页重算推荐。优先封装已有 policy、venue 和 media 工具能力，禁止网页执行命令行。

共同规则如下。列表接受 cursor 和 limit（默认 20，最大 100），返回 items 和 nextCursor，空为 `{"items":[],"nextCursor":null}`。所有写入含 requestId（UUID）、base（目标当前修订）、reason。服务端从令牌取身份和范围、校验字段白名单，并在事务内检查版本、记录前后值及 traceId。重复同请求重放原结果，不同内容同 ID 返回 409。401 清会话，403 拒绝越权，404 不可见，409 重读差异，429 退避，503 保持失败状态。以下除特别标注外均需授权，禁止缺省全校权限。

|任务与缺口|提议方法与相对路径|新增输入|最小返回|权限和特有异常|
|---|---|---|---|---|
|#41 身份复核|GET /v2/admin/session|无|uid、role、scopes、permissions、expires、authRevision|管理身份。撤权立即失效，403 无管理许可|
|#41 账号列表|GET /v2/admin/users|role、campus、enabled、q、分页|uid、显示标识、role、scopes、enabled、revision|账号管理员。400 越界，禁返私人资料与凭证|
|#41 变更授权|POST /v2/admin/users/{uid}/access|role、scopes、enabled|revision、revokedSessions、traceId|账号管理员另授 access.write。禁止自改，409 最后管理员保护|
|#41 工作台|GET /v2/admin/summary|campus、day、period|asOf、服务状态、总数、已核实数、待审数、缺图数、版本|本校目录只读。未采集返回 null，不混用访问、推荐与记餐|
|#42 申请分页|GET /v2/admin/changes|campus、day、period、operation、result、q、分页|现有申请字段及 mine、canReview、currentRevision、traceId|本校目录审核。游标失效 409|
|#42 场所层级|GET /v2/admin/venues 和 POST /v2/admin/venue-changes|读传 campus、parentId。写传 nodeType、nodeId、parentId、name、floor、action|节点 ID、父级、revision，写返回申请 id、影响供给数|场所维护与异人审核。400 模糊窗口，409 关联冲突，不能默默合并同名位置|
|#42 售罄|扩展现有 POST /v1/changes 的 operation 枚举，先协商兼容版本|售罄、对应供给和当餐上下文|原申请及当餐状态、过期时间|本校异人审核。过期 409。旧端未支持前不把暂停当售罄|
|#45 图片投稿|POST /v2/admin/media/submissions|multipart 文件、offerId、windowId、spec、kind、source、author、license、terms、takenAt、授权依据|submissionId、去元数据后的 sha256、受保护预览、status|本校媒体投稿。413 过大，415 格式不支持，422 无授权或不匹配，清除定位等 EXIF 后才允许预览|
|#45 审核、举报、撤图|GET /v2/admin/media 和 POST /v2/admin/media/{id}/actions|读按校园、供给、status 分页。写传 action、offerId、assetRevision|状态、绑定、版本、traceId|举报独立授权，审核异人。撤权立即失效，旧 URL 404，恢复不得绕过授权|
|#57 配置与回退|GET /v2/admin/config/drafts，POST 同路径，POST /v2/admin/config/drafts/{id}/review|campus、白名单 patch 或 restoreVersion，复核传 ok|diff、作者标识、影响范围、草稿 id、状态、config_version|配置编辑与发布分离。409 基准过时，422 参数非法。回退也生成新版本|
|#42 #58 审计与恢复|GET /v2/admin/audit，POST /v2/admin/audit/{id}/revert|campus、entityId、traceId、时间段、分页。恢复传目标版本|脱敏操作者、时间、原因、前后差异、关联请求、版本、可回退性，恢复返回新申请|按资源分别授权。拒绝跨校、旧基准、直接覆写历史和恢复已撤授权图片|

### 联调顺序

1. S1 继续验证三版本冲突、媒体失效、空目录、同名不同窗口及图片禁用。S2 核对会话撤权、价格核实对 tags 和 knownFree 的影响、学生访问范围与自审限制。
2. 先交付只读身份、授权汇总、分页和全量审计，再开放账号及场所变更。媒体及配置需先具备私有预览、异人复核和恢复能力。确认是否由既有 review 处理场所申请。
3. #58 使用正式候选 APK 和隔离服务联测，记录候选提交、时间、申请 ID、版本差异及匿名结果。发布管理写操作之前另行核准站点接入、会话策略、限速和回退，不在现有站点随意添加跨域放行。
