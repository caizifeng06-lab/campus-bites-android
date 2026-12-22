# US05 自愿维护小组、纠错和结果通知

[用户故事 #5](https://github.com/caizifeng06-lab/campus-bites-android/issues/5) · [供给及配料契约](supply-contract.md) · [本人登录与恢复](account-recovery.md) · [服务专项](../../server/test_maintenance_groups.py) · [批次索引](batches.json)

学生可以单独提交纠错，也可以主动加入校区小组并在每次提交时选择共享进度。所有申请仍须该校区获授权的另一位维护者复核。小组使用同一份目录申请、审核和版本记录。成员人数、组内身份、加入和退出均不影响菜单、推荐、价格或审核权。

本批在临时库使用合成账号，服务专项通过 12/12，包含在全套 216/216 内。没有连接生产、改动正式库或执行控制台操作。本记录只证明服务端开发测试。实际 APK、跨设备录像、体验验收与真人现场核价另行记录。

## 1. 小组与成员

以下路径相对于 API 基址。使用 `Authorization: Bearer <本次会话>`，POST 正文采用 JSON。组号与请求号采用小写、带连字符的 UUID。服务根据会话确定本人，客户端不用提交姓名、学号、用户标识或成员名单。

| 方法和路径 | 输入 | 成功结果 |
|---|---|---|
| `GET /v2/groups?campus=粤海` | 仅接收当前校区。学生可选择有效校区，维护者只可查看授权校区 | `campus`、`items` 小组列表、`changes` 组内动态、`unread` 本人未读结果数 |
| `POST /v2/groups` | `requestId`、`campus`、`name` | 创建者自动加入。初始 `revision=1`、`members=1`，返回 `group` 与 `replay` |
| `POST /v2/groups/{id}/join` | `requestId`、`baseRevision` | 学生本人加入，返回当前 `group` 和 `replay` |
| `POST /v2/groups/{id}/leave` | `requestId`、`baseRevision` | 学生本人退出，返回当前 `group` 和 `replay` |

`items[]` 和 `group` 共用下列字段。`id` 是服务生成的组号，`name` 是组名，`campus` 是校区，`revision` 为小组修订号，`members` 只提供人数，`joined` 表示本人是否在组，`founder` 表示本人是创建者且尚在组内。没有授予他人权限的接口。创建者退出后不自动转移身份，零成员小组仍能重新加入。

组名要求同校区唯一，2 至 12 个汉字，字符范围为 `[一-鿿]`。例如“午餐核价组”。拒绝联系方式提示、连续三位中文数字及冒充官方审核人员的字样。服务不读取真实身份生成组名。输入校验无法判断任意汉字组合是否恰好是人名，客户端也应提示不要填写姓名、学号及联系方式。

加入和退出以列表中该组的 `revision` 作为 `baseRevision`。每次变更只推进一次小组修订。断流后同号、同动作、同正文重试返回 `replay=true` 和当前卡片。若期间已退出，旧的加入请求不会再次入组。用新号重复加入、重复退出或提交过时修订会得到 409。完成操作后刷新列表。

## 2. 关联纠错及查进度

沿用 `POST /v1/changes`。仅在本人主动选择共享时给原正文添加顶层 `groupId`。小组修订不能代替供给修订。服务在同一写事务内验证申请人仍在组内，且组与供给属于同一校区。示例中的标识及价格均为合成值，实际提交从当前目录读取。

```json
{
  "requestId": "064404ba-c8cc-4798-96ed-026ad14aa718",
  "groupId": "da39e1fe-f0b3-4ec2-ab6f-d2771bfa850c",
  "operation": "价格变更",
  "baseRevision": 8,
  "proof": "午餐价目牌核对，同规格一份十三元",
  "item": {
    "id": "df289efc-a6ee-4f49-b01f-39f228693406",
    "revision": 8,
    "campus": "粤海",
    "place": "试验食堂",
    "stall": "02 号窗口",
    "name": "合成套餐",
    "spec": "份",
    "checked": "2026-12-21",
    "period": "午餐",
    "price": 13,
    "ingredientMode": "omit"
  }
}
```

申请人可用 `id` 或 `requestId`，同时提交时两者须一致。保留原 `operation`、`proof` 或等价 `reason`、`item` 及 `baseRevision` 语义。关联组的结果额外含 `groupId` 和 `groupName`。同号同内容只认一次。更改组号或取消关联后复用原号返回 409。相同申请人在同一组另起请求号重复提交完全相同的待审内容也返回 409。

- `GET /v1/changes/{id}` 用申请号查回执。本人和对应校区有审核权的维护者可以查看完整申请和证据，普通组员或越区者得到 404。组内申请详情另有 `canWithdraw` 和 `unread`。未关联小组的单项详情保持原结构。
- `GET /v1/changes` 延用本人和授权审核范围的最近 200 条列表。每条均有 `mine`、`canReview`、`canWithdraw`、`unread`。未关联小组的个人申请在此查看结果。响应丢失后优先使用申请号单查。
- `GET /v2/groups?campus=粤海` 的 `changes[]` 只含本人关联该校区小组的申请和目前所在组的动态。本人退组后可以继续跟进自己的申请，无法再读同伴动态。组内申请的未读计数只属于作者。

动态采用字段白名单，返回 `id`、`groupId`、`groupName`、`campus`、`name`、`place`、`stall`、`period`、`checked`、`operation`、`result`、`at`、`reviewed`、`mine`、`canWithdraw`、`unread`。`at` 与 `reviewed` 为毫秒时间，未审核时 `reviewed=0`。同伴只见已经公开的菜名与位置。尚无公开信息的新增申请显示“新增菜品”并留空位置。组内动态不返回申请人、审核人、证明材料、原始表单、审核理由、私人档案或冲突快照。

## 3. 审核、撤回和已读

| 操作 | 生效条件和状态 |
|---|---|
| `POST /v1/changes/{id}/review` | 正文为 `{"ok":true,"reason":"现场核对同规格价格"}` 或明确驳回。仅该校区授权的异人复核。供给修订、窗口代次和当餐条件均须有效。采纳只推进一次目录版本，驳回与版本冲突不改目录 |
| `POST /v1/changes/{id}/withdraw` | 作者发送 `{}`。仅待审核可改为“已撤回”，记录 `withdrawnAt`，重复撤回不重复写。撤回后不能再审核，也不增加未读数 |
| `POST /v1/changes/{id}/read` | 作者发送 `{}`，仅“已采纳”“已驳回”“版本冲突”可以标已读。重复点击不会改动首次已读时间，也不会修改原审核正文 |

后两项返回 `id`、`result`、`unread` 和 `canWithdraw`。非作者对他人执行这两项均返回 404，包括小组创建者和维护者。结果通知由认证查询读回，没有外部推送。

### 过时申请怎样展示

有组和无组均须同时判断 HTTP 状态与业务结果。审核返回 200 且 `result=版本冲突` 时，申请未被采纳。`old` 为原值，`item` 为申请值，`conflictReason` 为失败原因。`current` 记录审核冲突发生当时的同校区同供给快照，包括 `id`、`revision`、`status`、`priceCents`、`checked`、`period`。当时没有同号供给则为 `null`。仅“供应”状态提供有效价格，历史参考价不会充作当前售价。快照在本次审核事务内留存，后续菜单变动不改写它。

实测原价 12 元、申请 13 元，其他人先改至 14 元。过时申请返回 `conflictReason=changed` 和 `current.priceCents=1400`。之后改价至 15 元，原申请号重查或重复审核仍返回 1400 分。此时用过时修订另行提交，拒绝响应中的当次价格为 1500 分。

直接提交时的供给校验冲突可返回 409 和当次 `current`、`conflictReason`。原售罄申请遇到过餐或不再供应仍按 409 拒绝，原申请保留待审核，不生成虚假完成通知。处理时重新核对营业日、餐次与供给修订。

| 其他状态 | 处理 |
|---|---|
| 400 `bad_query`、`bad_group`、`bad_change` | 校验校区、名称、UUID、版本类型或多余字段 |
| 401 `session_expired` | 清空旧账号界面并重新登录 |
| 403 `group_forbidden`、`forbidden` | 非学生尝试加入、未加入、校区不符、越权审核或自审，禁止继续写入 |
| 404 `unknown_group`、`unknown_change` 或 `unknown_endpoint` | 小组或申请不可访问。不得据此推断他人申请详情 |
| 409 `group_exists`、`changed`、`request_id_reused`、`duplicate_change` | 名称已存在、版本或加入状态变化、同号异内容、重复待审。刷新并核对原操作 |
| 409 `already_reviewed`、`not_reviewed` | 状态已不允许该操作。重新获取申请结果 |
| 503 `storage_unavailable` | 保留原请求号。检查服务恢复后查询结果，再按原内容重试 |

## 4. 迁移和复测

`server.initialize` 在原事务中幂等创建 `menu_groups`、`menu_members`、`menu_group_requests` 和 `menu_change_reads`。小组申请在 `menu_changes.record` 留存组号、组名，在规范化请求中把组号纳入幂等比较。无组旧请求继续沿用原格式。已读记录与审核正文分开。系统不创建新审核权限，也不把历史个人提交自动转到小组。

专项在临时数据库验证旧申请升级、重复初始化、建表中断回滚，以及写入小组回执时中断后成员和修订均未变化。回退时先暂停新增小组操作，保留四张表及既有申请，核对未处理项与已撤回项。旧版没有小组、撤回和已读入口，不应在旧版界面继续处理相关在途申请。未实施生产迁移。

```powershell
python -m unittest discover -s server -p test_maintenance_groups.py -v
python -m unittest discover -s server -v
```

隔离日志统一使用 `us05-groups-` 前缀。以下索引仅列可公开的合成结果。

| 记录 | 实见 |
|---|---|
| `01-red.log` | 7 个新增测试因缺少小组入口失败，原接口返回 404 |
| `02-initial.log` → `03-focused.log` | 无组个人结果混入组内未读，实际 4 条，预期 3 条。按组过滤后 7/7 通过 |
| `04-read-red.log` → `05-read.log` | 已读时间写进原审核正文导致 2 项失败。独立保存后 10/10 通过，包括断流查回执、并发重放、旧库升级和事务回滚 |
| `07-conflict-red.log` → `08-conflict.log` | 3 个子例缺少冲突原因和冻结值。补齐后 12/12 通过 |
| `09-suite.log` | 全部 216 项服务测试通过。小组新增、窗口暂停、关闭、复业后重新核实，调价后详情、推荐、比价版本一致，原 1200 分消费记录保持不变 |

正式双设备录像及指定目录版本 8→9 的证据仍由整体验收采集。此处的专项断言校验隔离库原版本仅递增一次。
