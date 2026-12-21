# US01 当餐供给、价格与配料服务契约

本批属于 P0 功能开发，供 Android 与 Web 协作。已在临时 SQLite 通过真实 WSGI 路由验证，未计入正式轮次。基线 `111a740`，首批改动 `f8ae721`，单侧数组兼容修正随 [批次索引](batches.json) 更新。以下 UUID、菜品和证明均为合成示例。

| 关联 | 本批可用能力 | 对接及验收状态 |
|---|---|---|
| [#1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1) | 当餐核实、历史参考、价格纠错、配料有效期 | 服务已验证。现场核价与真实配料取证保留 `FIELD_PENDING` |
| [#42](https://github.com/caizifeng06-lab/campus-bites-android/issues/42) | 扩展 `POST /v1/changes` 与原异人审核，新增当餐售罄 | 服务已验证。Web 待接售罄、恢复、配料选择及失效提示。管理分页和场所层级管理另按 US31 验收 |
| [#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52) | 店内供给状态、可选数、过期游标 | 服务已验证。Android 和 Web 同时操作的证据单列 |
| [#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45) | 单独改价保留原供给与合法图片关联 | 已验证身份和关联不变。图片授权及撤回仍由原媒体策略控制 |
| [#58](https://github.com/caizifeng06-lab/campus-bites-android/issues/58) | 请求追踪、拒绝、重试及事务回滚 | 本批覆盖原供给申请与审核。跨资源审计、恢复接口及正式跨端验收独立跟踪 |

## 1. 读取与提交

所有请求均为现有服务基址下的相对路径。读写使用 JSON，鉴权采用 `Authorization: Bearer <会话>`。不在浏览器日志、证据、申请理由中保留身份或令牌。旧 [控制台契约](../console/contracts.md) 中关于“改价时空数组清空配料”及“售罄待实现”的描述在本开发分支由下表更新。线上部署状态未经本批确认。

| 方法与路径 | 输入和用途 |
|---|---|
| `GET /v2/bootstrap?campus=粤海` | 获取营业日、餐次规则和 `catalog_version`、`media_version`、`config_version`。日期及餐次由校区策略决定 |
| `GET /v1/catalog`、`GET /v1/menus`、`GET /v2/offers/{id}`、`GET /v2/compare` | 公共查询用 `campus`、`day`、`period` 字符串，比较加 `left`、`right` 两个供给 UUID。菜单支持 `q` 搜索和 `version` 分页校验 |
| `POST /v2/selection`、`POST /v2/directory` | 公共或本人读取，JSON 传相同校区与餐次。个人跳过传 `skipped` 供给 UUID 数组，换菜传 `action=replace` 和 `previous`。详情、比较、店内匹配复用当前供给 |
| `POST /v1/changes` | 登录学生可提议，维护者仅可在授权校区提议。审核前不改变公共状态 |
| `GET /v1/changes`、`GET /v1/changes/{id}` | 本人或该校区维护者可读。列表最近 200 条，空时返回 `{"items":[]}`。申请中 `old` 和 `item` 是变更时快照，当前状态重新查详情 |
| `POST /v1/changes/{id}/review` | 本校区另一位维护者提交 `{"ok":true,"reason":"已核对窗口当餐供给"}`。`false` 驳回。申请人是维护者时，采纳前再次检查其权限 |
| `POST /v2/me/meals` | 登录用户按原账本契约提交 `requestId`、`base`、`data.offer` 和 `data.context`。写入前按三版本、供给修订、当餐及个人硬限制重新检查。成交快照的价格不随菜单变化 |

校内供给申请示例沿用原字段。`id` 为本次申请 UUID，`item.id` 为稳定供给 UUID。`proof` 是 1 至 160 个可打印字符。可用 `requestId` 代替 `id`、`reason` 代替 `proof`，同时提供时须一致。`item.revision` 为必填非负整数，新增填 0，其他操作按当前详情取值。可选 `baseRevision` 必须与之相等。`item.checked` 是营业日 YYYY-MM-DD，`period` 为配置中的当餐名称。`placeId` 和 `windowId` 可省略，传入必须与实际位置一致。校区、店名、窗口、菜品及规格也需匹配。新增菜可沿用已更名窗口的稳定 ID。

~~~json
{
  "id": "00000000-0000-4000-8000-000000000010",
  "operation": "价格变更",
  "proof": "隔离演练价牌，原价 10.01 元，新价 11.09 元",
  "item": {
    "id": "00000000-0000-4000-8000-000000000001",
    "campus": "粤海", "kind": "校内", "place": "试验食堂",
    "stall": "02 号窗口", "name": "合成套餐", "spec": "份",
    "revision": 8, "checked": "2026-12-21", "period": "午餐",
    "price": 11.09, "ingredientMode": "omit"
  }
}
~~~

同一申请获采纳后的响应节选。`requestId`、`traceId` 均取申请号，可用原详情路径追踪本次操作。`at` 和 `reviewed` 沿用 Unix 毫秒。供给及配料核实时间和到期时间使用 Unix 秒，截止时刻已失效。示例中配料证明早于改价核实。

~~~json
{
  "id": "00000000-0000-4000-8000-000000000010",
  "requestId": "00000000-0000-4000-8000-000000000010",
  "traceId": "00000000-0000-4000-8000-000000000010",
  "baseRevision": 8, "result": "已采纳",
  "item": {
    "id": "00000000-0000-4000-8000-000000000001",
    "revision": 9, "status": "供应", "supplyState": "verified",
    "price": 11.09, "priceCents": 1109, "referencePriceCents": null,
    "verifiedAt": 1797825640, "expiresAt": 1797825700,
    "ingredientState": "verified", "ingredientVerifiedAt": 1797825600,
    "ingredientExpiresAt": 1797825660, "tags": ["清淡"], "knownFree": ["花生"]
  }
}
~~~

## 2. 供给状态与恢复

公共状态只在审核采纳事务中变更。单菜以供给 UUID、营业日、餐次和窗口启停代次定位。`售罄`、`暂停供应` 和窗口操作不发配料模式，无需发送价格。改价示例换为 `operation="售罄"` 并删去 `price` 与 `ingredientMode` 即可提议。

| 操作 | 作用范围与到期 | 恢复条件 |
|---|---|---|
| 本餐跳过 | 仅影响本次传入的个人筛选，不写库存，不更新公共版本 | 从个人 `skipped` 移除即可 |
| 售罄 | 只允许当前已核实且在供的单个供给。授权审核通过后 `status=售罄`、`supplyState=unavailable`、`price=null`、`priceCents=null`。持续到当餐结束，独立于较短报价有效期。节假日或时段策略作废可提前失效 | 本餐内只能走“重新供应”，需新价格和证据。过餐回待核实，其他餐次不自动供应 |
| 暂停供应 | 单个供给当餐暂停，按普通核实时限或餐次结束先到者失效。返回 `status=暂停供应`，当前价为空 | 有效期内走“重新供应”。不允许以改价或普通核实绕开暂停或售罄 |
| 窗口暂停、窗口关闭 | 仅明确窗口。影响同一窗口下所有供给及餐次，持续至复业。未核实窗口不接受批量操作 | “窗口复业”递增窗口代次并使旧核实失效。各供给须另行核实，兼容复业后“重新供应”加新价与证明 |
| 核实供应、新增、重新供应 | 需本餐新价格及本次证明。核实后 `supplyState=verified` | 过期只展示历史参考或未知。未核实供给不可仅用“价格变更”激活 |

搜索、详情可以展示失效状态。推荐及换菜剔除失效供给，比较时任一方失效或规格不一致都返回 `differenceCents=null`，即使传入最新修订也不能记失效供给。可选数和价格区间只统计有效供给。

## 3. 价格与配料

- `price` 是元，JSON 数值 0 至 999.99，最多两位小数。服务端按十进制换算为 `priceCents` 整数分。写入时只认 `price`，忽略旧端回传的只读 `priceCents`。`0` 明确表示免费，`null` 表示无报价。
- `referencePriceCents` 是历史参考价，可为空。待核实或过期时 `price` 和 `priceCents` 可能展示历史参考，客户端须同时读 `supplyState` 与 `status`。仅有效的“供应”可作本餐成交价。周边纠错沿用 `周边纠错`，不生成校内可选供给。
- `tags` 和 `knownFree` 均使用配置枚举字符串数组。后者表示已确认不含哪些配料。未知、清空或过期时数组为空，不满足相应硬忌口。配料到期可能早于报价，客户端按两者最早到期刷新并重新获取分页。

| `item.ingredientMode` | 输入 | 效果 |
|---|---|---|
| `omit` | 不传数组，兼容两个空数组。勿传 `ingredientProof` | 仅改价时保留原有效证据，沿用原核实时间与截止规则。过期后不再提供标签和确认不含项。新增、核实及恢复供应默认未知 |
| `clear` | 同时传 `"tags":[],"knownFree":[]`，不传证明 | 明确清空，返回 `ingredientState=cleared`，时间归零 |
| `verify` | 两数组都传且至少一项非空。另传 `ingredientProof`，1 至 160 个可打印字符 | 审核采纳后按新证据重新计时。申请详情 `ingredients` 记录模式、状态、证明来源及本次证明。公共详情无证明原文，后续改价引用来源号，不转抄其他申请人的证据 |

旧客户端改价未传模式时，缺两数组或两空数组均按省略处理。只回传一个数组时，原声明及其子集按省略处理，两侧原值及截止时间都保留。两数组齐全且至少一个非空时保留旧端对原声明的缩减能力。以上均不允许增加新声明或延长有效期。旧端对新增、核实及重新供应提交非空声明时沿用原合并证明。历史库免改表，旧核实记录保留原时限，无法区分配料来源的历史改价记录降级为 `unknown`。改价不得变更供给编号、规格、窗口和合法媒体。

## 4. 冲突、超时与复验

| 信号 | 客户端动作 |
|---|---|
| 200 `待审核`、`已采纳`、`已驳回`、`版本冲突` | 必须读 `result`。旧审核协议中版本冲突也会返回 HTTP 200，不能提示采纳。仅采纳推进目录版本。审核后重新拉取三版本及详情 |
| 400 `bad_price`、`bad_ingredient_mode`、`ingredient_proof_required`、`bad_change`、`ambiguous_window` | 修正字段、证据或窗口，不按原载荷重试 |
| 401 / 403 / 404 | 重新认证或核对校区、复核人、资源可见性。游客不可提议，学生不可审批，不可自审、跨校或在维护权限撤销后继续采纳 |
| 409 `stale_day`、`not_available`、`changed`、`window_closed`、`restore_required`、`not_paused` | 售罄审批时已跨餐或原供给已过期会拒绝。刷新当餐、位置与修订后决定是否重新申请，过时待审单可驳回 |
| 409 `request_id_reused`、`already_reviewed` | 同一申请号换载荷或审批决定相互冲突。先取申请详情，不覆盖旧决定 |
| 超时、429、503 `storage_unavailable` | 用原申请号查询。提交时同一作者、申请号和规范化请求幂等，审核时同一审核人、结论和理由幂等。429 遵守 `Retry-After` 秒，503 限次退避，保留原请求。切勿生成新号盲重投 |

已提交的纠正通过基于当前修订的新申请补偿，再由另一位授权维护者审核。保持旧记录只读。旧程序不识别独立配料到期及售罄规则，回退服务前应停止接收本批新增操作，核对存量当餐记录及证据，必要时等本餐结束后再切换。不要用旧程序直接恢复或延长原配料证据。

### 隔离复测

在仓库根目录运行以下命令。用例自行建立临时 SQLite、合成身份及受控校区时钟。

~~~text
python -m unittest discover -s server -p test_supply.py -v
python -m unittest discover -s server -v
~~~

本批专项 12/12、合并并行改动后的工作区服务测试 155/155。专项覆盖正常、空列表、越权、幂等、冲突、证据过期、旧记录降级、私有证明隔离、同窗口新增、停业复业、写后中断回滚、响应丢失及限流。429 使用事务边界注入验证响应头，超时在事务完成后丢弃 WSGI 响应，未做公网限流压测。隔离日志在本机 `cb-delivery` 证据目录，首轮失败 `us01-http-01-red.log`，边界失败 `us01-http-04-boundary-red.log`，隐私及窗口兼容失败 `us01-http-07-privacy-red.log`，专项复测 `us01-http-08-privacy.log`，全量复测 `us01-http-09-integrated.log`。这些记录不替代候选 APK、浏览器跨端演练、正式轮次、现场或生产验收。

后续单侧数组专项复现旧端只回传标签时误清空另一侧的已核实声明。修正后再测只回传任意一侧的空数组、原值、子集，验证另一侧、原时限和重放结果不变。新声明、错误模式和过期后回填均被拒绝。专项 13/13，全量 156/156。对应日志依次为 `us01-http-10-partial-red.log`、`us01-http-11-partial.log`、`us01-http-12-final.log`。

### P0/R02 同秒核实与回退

审核记录新增可选整数 `verifiedConfigVersion`。报价取采纳时的校区配置版本，配料取 `ingredients.verifiedConfigVersion`，沿用原材料证明时也沿用原版本。客户端不要提交这两个字段。历史记录缺值时按最早可能生效的策略计算，必要时重新核实。新核实可以采用当下的期限，后来缩短有效期仍会提前终止旧证明。已撤的未来预约不生效。

本次不改表，不需要重写申请。回退程序前须保留审核原始 JSON，旧程序会忽略新增版本，可能重新出现同秒延长问题。不能以旧程序显示的期限为准重新放行，须先停用受影响供给并重新核实。复现步骤和版本见[接口交接](web-api.md#p0-r02)。
