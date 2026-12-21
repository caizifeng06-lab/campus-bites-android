# 食间 0.5.0 · S2 个人账本

相关任务为 #39、#38、#9。主接口见[服务接口设计](contract-v2.md)，代码见 [ledger.py](../../server/ledger.py)。这是独立云库内的个人资料读写，不提供整包上传、客户端下载备份或游客建档。

## 归属和版本

服务端通过有效会话找到 `users.uid`。学生和维护者都只能读写自己的账本。维护者对校区供给的管理授权不延伸到学生资料。0.4 账号的用户名、角色和校区权限按[旧字段映射](old-to-new.csv)保留，旧快照版本只用于切换校验。

| 数据 | 归属与更新 |
| --- | --- |
| ledger_heads | 每个 UID 一个当前版本。新账号读版本 0，第一次成功写入才建行 |
| profiles | 按 UID 和字段保存常用校区、地点、预算、喜欢、固定忌口及辣度。清除常用预算传 null |
| marks | 按 UID、供给、标记种类区分收藏和手动避雷。两种标记独立保存 |
| meals | 按 UID 和就餐 ID 保存当时的菜名、规格、类别、地点、价格、日期、餐次和来源。后续调价不改旧账 |
| feedback | 按 UID 和就餐 ID 关联评分、原因、后续动作、备注。删除原餐一并撤销其反馈 |
| selection_history | 每次记录只有本人的供给编号、选择、业务日期和餐次。浏览或选定不计为吃过 |
| ledger_requests | 同一 UID 下请求号唯一。保存操作、载荷摘要、时间、版本及最新响应。新版本成功后清空旧响应正文 |
| ledger_changes | 按改动字段记录版本与撤销所需旧值。同一字段被再次修改时清除其旧撤销值，保留版本痕迹 |

旧资料由受控迁移入口校验并隔离异常项。只有首次认领才能写入 `import_legacy`。空快照的删除版本也保留。已有账本、重复迁移、旧客户端整包覆盖均不能复活已删资料。

## 客户端调用

每次写入生成新的 UUID 请求号，携带上次确认的个人 `base` 及 `data`。以下均为合成示例。

```json
{"requestId":"0d3e8b48-d784-467c-914d-a60146733432","base":0,"data":{"budget":18,"likes":["家常"]}}
```

- 成功响应返回 `revision`、`requestId`、`resource`、`at`、`replay` 和规范化 `result`。时间为毫秒。界面只在当前登录身份仍匹配且已确认成功时更新。
- 超时后先 GET `/v2/me/requests/{requestId}`。同一版本的回执含结果，较旧回执只说明当时已提交及当前版本，需重读。无回执时可用同一请求号、操作、基准和原载荷重试。服务器不会重复入账。
- 409 时刷新本人资料并展示变动。重新确认后使用新请求号。不要用新版本直接重发旧内容。更换账号、退出或杀进程后放弃未确认草稿。
- GET `/v2/me` 返回本人完整状态。GET `/v2/me/{resource}` 读取单项。每个响应的 `revision` 是个人账本版本，不能拿供给修订替代它。

### 各资源的写入

| POST 路径末段 | data |
| --- | --- |
| profile | 只传本次修改的字段。预算为整数元或 null。临时预算、临时忌口和跳过集合不写档案 |
| marks | offer、kind、enabled。kind 取 favorite 或 blocked。开启时携带 context 并复核供给，关闭时允许移除已下架供给的旧标记 |
| meals | 手填传 source 为“手填”，另传 name、day、period。priceCents 可省略或为 null，表示缺价。可选 location、spec、category 和反馈字段。day 传空字符串表示日期不明 |
| meals | 推荐餐传 offer、context，可同时传评分等反馈。服务端从当前供给生成快照。手填记录可按 id 编辑，已核实推荐快照仅允许改反馈。删除传 id 和 delete 为 true |
| feedback | mealId 加 rating、note、action、comment 中至少一项。仅评分不改变长期偏好。撤销该餐反馈传 mealId 和 delete 为 true |
| history | day、period、ids、chosen。未选定传空字符串。只允许选择列出的供给。清空传 delete 为 true |
| undo | target 填本人的原请求号。只反转原写入的字段。后续另改预算不妨碍撤销喜欢。相同字段改后又改回仍有版本冲突，不能覆盖 |

核心写入由一次 SQLite 写事务保护。并发的两个请求基于同一个版本时只能有一个不同的变更成功。撤销也是显式新写入。删除后正常读取、报表、旧回执均不再返回该内容。为了支持用户主动撤销，服务端仍保留对应撤销前值，直到该字段被覆盖或撤销完成。正式部署前需明确撤销记录保留期限与彻底删除流程。

推荐餐的 context 使用当餐选择条件，另附 `catalog_version`、`media_version`、`config_version` 和所选供给 `revision`。版本、价格、核实有效期和硬性限制不再满足时，重新读取并确认，禁止自行写入替代菜。

## 报表与复核

GET `/v2/me/report?range=last7` 返回 `report`。近 7 天和近 30 天分别用 last7、last30，含当前业务日。week 从本周一开始，month 从本月首日开始。all 含全部记录，unknown 只列日期不明。按 day 精确选择一天。可叠加 rating、category、note、period、source、action、offer，name 和 location 支持包含查询。

返回 count、liked、unpriced、undated、priceCents、groups 和对应 meals。仅对已知金额求和。没有原因的记录归入“未填原因”，没有类别的归入“未分类”。收藏不计为喜欢。编辑、删除和撤回后重读即可重新统计。

```powershell
python -m unittest discover -s server -p test_ledger.py -v
python -m unittest discover -s server -p test_legacy.py -v
python -m unittest discover -s server -p test_sync.py -v
```

账本测试覆盖同版本双连接写入、请求丢失后回执核对、跨 UID 拒绝、删除后重放、撤销冲突、历史清空后恢复、新旧价格分离、六餐统计与日期边界。旧快照测试和登录接口测试分别验证迁移与会话。Android 双端、弱网和界面验收另在 S3 至 S5 执行。
