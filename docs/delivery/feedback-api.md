# US04 自愿反馈、试算与撤回

[原任务 #4](https://github.com/caizifeng06-lab/campus-bites-android/issues/4) · [推荐依据 #55](https://github.com/caizifeng06-lab/campus-bites-android/issues/55) · [普通记餐](receipt-api.md) · [推荐对照](rank-replay.md) · [提交索引](batches.json)

普通记餐不要求评价或试算。只有本人主动提交的反馈才写入私人账本。重复选择“太油”只产生建议，达到阈值不会自行把“少油”写入偏好或修改忌口。服务端按既有餐次记录和反馈实时重算，未新增数据表。

## 1. 读取与选择作用范围

| 请求 | 用途 |
|---|---|
| `GET /v2/me` 或 `GET /v2/me/meals` | 读取本人当前个人版本 `revision` 及原餐次。餐次编号为 `meals[].id`，有对应供给时 `offer` 为供给 UUID |
| `GET /v2/me/feedback` | 按 `mealId` 读取本人有内容的反馈，不分页。撤回整条反馈后该项消失 |
| `POST /v2/selection` | 使用当前校区、营业日、餐次和本餐筛选。返回建议 `feedbackSuggestion` 及生效来源 `effective.lessOilSources`、`effective.avoidedMealSources` |
| `POST /v2/preview` | 本人主动展开时比较同菜单的 `before` 和 `after`。不写入账本，不替用户确认建议 |
| `POST /v2/me/feedback` | 单餐新增、部分修改、确认建议或删除反馈。仅修改本人目标餐的私人反馈 |
| `POST /v2/me/undo` | 传原请求号撤销本人操作。后续同餐编辑会使旧撤销失效 |
| `GET /v2/me/requests/{requestId}` | 断流后查原回执。当前版本可读结果，旧版本不得恢复反馈正文 |

个人接口要求 `Authorization: Bearer <会话>`。未登录可看公共推荐，来源数组为空，建议为 `null`。维护者不能借校区身份访问学生的私人反馈。Web 管理端不代理上述个人读写。

| 用户选择 | `action` 值 | 实际后果 |
|---|---|---|
| 跳过 | 不提交反馈 | 保留已确认的餐次，近期吃过仍可降权 |
| 仅记下这次 | `仅记录` | 只保留评分、原因、备注。明确退回此范围会停止本餐原有的长期作用 |
| 只避开这一道 | `只避开这道菜` | 只排除该供给，`effective.avoidedMealSources` 给出 `mealId`、`offer`。未关联供给的手填或粘贴餐不能选择该范围 |
| 以后优先少油 | `以后少油` | 对已核实且合格的少油菜按当前权重加分，初始 +6。多个来源也只加一次，`effective.lessOilSources` 列出全部生效餐次编号 |

手工避雷、反馈避开、档案忌口和临时跳过分开计算。撤回一条反馈不能移除其他来源已生效的限制。本人反馈不写入公开评价。界面按餐次编号回查原日期和菜名，不以同名菜替代。

## 2. 输入示例和建议确认

统一写入参数沿用 `requestId`、`base`、`data`。请求号为 16 至 64 位字母、数字、下划线或连字符，推荐 UUID。`base` 为当前个人非负整数版本。`data.mealId` 指本人已保存的餐次。`rating`、`note`、`action` 取校区配置枚举或空字符串，`comment` 最多 120 个可打印字符。部分修改只提交要改变的字段。以下为合成示例，编号与版本从当前会话读取。

~~~json
{
  "requestId": "00000000-0000-4000-8000-000000000041",
  "base": 2,
  "data": {
    "mealId": "00000000-0000-4000-8000-000000000091",
    "rating": "一般", "note": "太油", "action": "仅记录"
  }
}
~~~

`feedbackThreshold` 使用当前校区配置，初始为 2。反复编辑同一餐只算一个来源。只有不同餐次的“太油”记录累计达到阈值、当前没有已生效的少油选择、且存在可安全采用的来源时才返回建议。当前只对已有明确作用范围的“太油 → 以后少油”提供该建议，其他原因作为私人记录。已明确只避开某道菜的记录可以作为观察依据，但不会被选作确认目标。所有依据均已明确避开时不弹可应用建议。

~~~json
{
  "feedbackSuggestion": {
    "action": "以后少油",
    "mealId": "00000000-0000-4000-8000-000000000091",
    "sources": [
      "00000000-0000-4000-8000-000000000091",
      "00000000-0000-4000-8000-000000000092"
    ],
    "threshold": 2, "campus": "粤海", "config_version": 1
  },
  "effective": {"lessOilSources": [], "avoidedMealSources": []}
}
~~~

只有用户明确点击应用后才发送以下请求。取建议返回的 `mealId`，不要把建议中的每一餐都改成少油。`confirmSuggestion` 含当时的完整来源编号数组、校区和配置版本。旧调用省略校区时回落到本人档案校区或服务默认校区。临时切换校区时应明确传入建议中的 `campus`。

~~~json
{
  "requestId": "00000000-0000-4000-8000-000000000042",
  "base": 4,
  "data": {
    "mealId": "00000000-0000-4000-8000-000000000091",
    "action": "以后少油",
    "confirmSuggestion": {
      "sources": [
        "00000000-0000-4000-8000-000000000091",
        "00000000-0000-4000-8000-000000000092"
      ],
      "campus": "粤海", "config_version": 1
    }
  }
}
~~~

事务内重算本人建议，比较完整来源集合、可应用目标、配置版本与个人版本。此模式不可夹带其他评分、原因或备注。采纳只修改目标餐的 `action`，保留该餐原评分、原因和备注。来源数组用于当次校验。服务并不额外保存一份完整推断档案。原有的单餐主动选择仍可直接提交 `mealId` 与 `action`。用户关闭建议不调用写入。

响应节选如下。随后重读推荐，`feedbackSuggestion` 为 `null`，`effective.lessOilSources` 包含已确认的餐次编号。

~~~json
{
  "revision": 5, "requestId": "00000000-0000-4000-8000-000000000042",
  "resource": "feedback", "replay": false,
  "result": {
    "mealId": "00000000-0000-4000-8000-000000000091",
    "rating": "一般", "note": "太油", "action": "以后少油", "comment": ""
  }
}
~~~

## 3. 可选试算

旧餐发 `POST /v2/preview`。`base` 可选，推荐携带以便阻止旧页面覆盖近期操作。`context` 传当前校区、营业日、餐次及同一快照的目录、媒体和配置三版本，可含实际本餐条件。已记录餐次按 `mealId` 校验归属，不强制伪造当前供给修订。若另传 `offer` 必须与该餐一致。旧端传入的非负整数 `context.revision` 仍可用。只传评分或原因时，预览保留原来的作用范围。

~~~json
{
  "base": 4, "mealId": "00000000-0000-4000-8000-000000000091",
  "context": {
    "campus": "粤海", "day": "2026-12-21", "period": "午餐",
    "catalog_version": 7, "media_version": 0, "config_version": 1,
    "budget": 15, "exclude": ["花生"]
  },
  "action": "以后少油"
}
~~~

- 响应外层及 `before`、`after`、非空 `next` 各自包含 `schema_version`、`campus`、`day`、`period`、`catalog_version`、`media_version`、`config_version`。外层 `base` 指本次读取的个人版本。展示前逐一核对，版本不一致先重新读取。
- 已记录餐次的 `next=null`。原有未记餐试算传 `offer`、`context.revision` 及三版本，重新核验当前供给，`next` 是在同一菜单下的下一餐预测。`keep=false` 仅取消预测中的临时忌口，档案硬限制仍生效。
- 普通一键记餐不主动调用该接口。试算成功也不会自动保存。取消无需写入，不把试算的结果或来源加入真实账本。

## 4. 撤销、重试与兼容

- 只停止某条长期作用时，`data` 传 `mealId` 和 `action="仅记录"`。保留的“太油”原因仍可参与待确认提示，但不会自动生效。清除整条反馈时传 `mealId` 和 `delete=true`。删除原餐时级联删除反馈。
- 撤销最近一次原操作，使用新请求号与最新个人版本调用 `POST /v2/me/undo`，`data.target` 指向原写入请求号。独立编辑的预算、忌口与档案不回滚。其他已生效的少油来源或手动避雷仍然有效。
- 当前个人版本下，同一请求号、操作、基准和数据重复提交返回原回执，不重复应用。超时先查本人请求号，再按[迟到回执规则](receipt-api.md)处理。不得跨账号重放。遇到 429 按服务端等待时间退避，503 保留错误和重试入口，禁止假报成功。
- 400 表示格式、枚举、重复来源、缺少必要版本或无绑定供给。401 需要重新登录，403 拒绝冒用身份，404 表示本人不可见或餐次不存在。409 `changed`、`suggestion_changed`、`request_id_reused`、`undo_conflict` 都需重读并由用户重新决定。不能换上新版本自动应用旧建议。
- 无迁移脚本、无新增表，沿用 `meals`、`feedback`、`ledger_requests` 和 `ledger_changes`。旧读者可继续读 action 和 sources。旧服务缺少可核对的目标及配置时不显示直接应用按钮。回退后重读原账本，不复制私人数据到管理端。

## 5. 开发验证

~~~text
python -m unittest discover -s server -p test_feedback_scope.py -v
python -m unittest discover -s server -v
~~~

| 编号 | 临时库实见 |
|---|---|
| US04-01 | 仅记录、只避一道、以后少油分别比较预览与保存后的结果。手填无供给不能只避一道。撤回反馈保留手工避雷 |
| US04-02 | 原先已有餐只改原因会把试算中的少油作用清空。修正后保留。试算前后个人数据相同，旧餐无下一餐预测，三版本与校区日餐次一致，变价旧请求拒绝 |
| US04-03 | 同一建议重复提交只生效一次。改预算和严格不辣后撤销原反馈，保留后续独立设置。多餐确认不叠加分数，注销重登后撤回一条仍保留另一条，删除最后来源后重算 |
| US04-04 | 连续编辑同一餐三次不达阈值。两餐同类原因只提示，未确认时推荐分数不变。伪造来源、权限不符、配置阈值改变或旧版本均不能采纳 |

[服务专项](../../server/test_feedback_scope.py) 8/8、当时的服务全量 190/190 通过。本机隔离日志位于 `D:/Android/setup/cb-delivery`，首批失败见 `us04-feedback-01-red.log`，初步复测见 `us04-feedback-02-check.log`。扩充验证时曾误把主动调价的公共版本变化判成私人账本变化，保留 `us04-feedback-03-scopes.log`。现分别断言调价前完全一致，调价后仅公开目录版本增加一次。复测见 `us04-feedback-04-scopes.log` 和 `us04-feedback-05-suite.log`。

本页只覆盖临时 WSGI、合成身份及受控时钟。服务故障和限流注入、实际 APK 交互、真人试点及生产均未由该专项验证，不计入正式轮次。
