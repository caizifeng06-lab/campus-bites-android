# 食间 0.5.0 服务接口设计

## 兼容策略

0.4.0 的 GET /health、/v1/menus、/v1/catalog、/v1/changes 以及注册、登录、退出路径保留，读接口扩展版本字段。参考目录与当餐状态可匿名读取，见 [S1](S1.md)。切换时先冻结旧客户端写入，导入旧云端快照，按 UID 核对，最后启用新版分项接口。旧版 /v1/data/{user} 不再恢复或写入，登录也不触发客户端迁移。主机配置、部署与正式数据切换由管理员负责。

## 身份

- POST /v1/register 和 POST /v1/login 接收 `{"user":"student_demo","password":"<仅限合成输入>"}`，成功返回 user、uid、role、scopes、token、expires、revision。客户端会话仅在内存持有。注册只创建学生。重名 409。错误凭据 401，过多请求 429。
- POST /v1/logout 接收空对象，成功撤销本次会话。GET /v2/me 与子资源使用 Authorization Bearer 会话，身份只由服务器解析。客户端不能指定他人的 UID。读取时复核有效期与校区，过期 401，权限不足 403。
- 请求和响应 UTF-8 JSON。HTTP 状态携带错误分类，响应至少有 error 字段。匿名读取发生 401 应提示服务异常，不触发登录循环。

## 本人资料

GET /v2/me 返回 revision、profile、favorites、blocked、meals、history，含反馈来源与本人版本。GET /v2/me/{resource} 支持 profile、marks、meals、feedback、history 和 report。POST /v2/me/{resource} 使用以下格式。预算为整数元，规范报价与就餐金额用整数分。以下所有示例均为合成说明。

```json
{"requestId":"demo_profile_00001","base":0,"data":{"budget":18,"likes":["家常"]}}
```

| 写入资源 | data 和约束 |
| --- | --- |
| profile | 部分字段 campus、place、budget、likes、avoids、spice。null 预算表示清除常用预算 |
| marks | offer、kind 为 favorite 或 blocked、enabled 布尔值。开启前传 context 复核当前供给 |
| meals | 手填 name、day、period、priceCents、source。确认推荐需 offer 与 context，按服务端价格、规格和菜名生成快照。编辑或删除按 id 定位，删除带 delete 为 true |
| feedback | mealId、rating、note、action、comment，反馈归原餐。撤回传 mealId 和 delete 为 true |
| history | day、period、ids 与 chosen。选定不增加吃过的次数 |
| undo | target 为原操作 requestId。仅允许回退本人对应字段，后续独立修改保留，发生覆盖冲突应提示复核 |

成功响应包含 revision、requestId 及规范化结果。事务中检查本人基准版本和操作去重。相同请求重放不得二次写入，复用请求号改变载荷应拒绝。超时先 GET /v2/me/requests/{requestId} 查回执，未核实前保留内存草稿。冲突示例 `{"error":"changed","revision":2}` 使用 409，重读差异后由用户决定。删除保留版本，旧写入及迁移重跑不能复活资料。

## 选餐、比较与反馈试算

POST /v2/selection 可匿名调用。带令牌时按会话读取档案、避雷和近期已确认记录。游客不能查昨天。服务端只返回当餐符合硬性条件的供给，最多三项。示例中的业务日由 bootstrap 提供。

```json
{"campus":"粤海","day":"2026-12-21","period":"午餐","budget":15,"light":true,"exclude":["花生"],"strict":false,"yesterday":false,"place":"","skipped":[],"seen":[],"action":"rank"}
```

省略本餐预算时使用个人预算或运营默认。显式覆盖即使与默认相等也保留。action 为 rank、batch、replace 或 confirm。只有 batch 去重 seen，replace 以 previous 供给判断同一窗口，不能恢复明确跳过的菜。响应含 items、reasons、failures、state、suggestion、有效条件与版本。confirm 复核选定供给及原修订，无写入。价格变化、过期或限制不符不得自动换菜。

写入或确认时 context 由以上查询条件与 catalog_version、media_version、config_version、revision 组成，revision 是供给修订。购买与下单不属于本轮。POST /v2/preview 只供登录用户使用，基于同一版本试算反馈前后与下一餐结果，确认前不落正式资料。

## 目录变更

学生 POST /v1/changes 提交 id、operation、proof 和 item。GET /v1/changes 读取本人进度和授权范围待审。POST /v1/changes/{id}/review 接收 `{"ok":true,"reason":"合成测试票据已核对"}`。禁止自审、跨校区和学生发布。版本、校区范围及停复业代次须在审核事务中重新检查。周边资料更正不得发布为校内当餐供应。

## 异常与恢复

| 状态 | 操作 |
| --- | --- |
| 400 / 413 | 指出输入问题或请求太大，修改后重新提交 |
| 401 / 403 | 会话过期清理后登录，无权操作直接说明 |
| 404 / 409 | 目标已移除或版本冲突，放弃旧确认并重新读取 |
| 429 / 503 | 稍后重试或服务暂不可用，保持未确认状态 |
| 断流 | 先核对原请求号，不能离线排队，换号后不得重放 |

## Android 0.5.0 读取和写入补充

- 初始化返回 places、placesByCampus 与 deliveryPlaces，按未下架的供给去重计算。当前校区的手动选择和长期档案的地点选择共用服务端字典。外卖线索仅说明历史资料，未证明当前配送范围。
- 客户端先以 selection 的 confirm 模式核对当前供给。登录后选定写 history 时附带 context，服务端在历史写入事务再次核对修订、校区、日期、餐次、忌口和预算。写入只记选定与备选编号，不将临时筛选写进档案。游客不提交历史。
- 报表 count 只统计确认餐。liked 是明确喜欢，feedback 是有原因、备注或明确调整动作的餐数，三者有交集。手填金额未知用 null 保留，不能推断为免费。
- 账号角色、授权校区和本人资料取自同一会话。所有本机缓存和待核对请求只在当前进程。收到超时回执时还需比较 currentRevision，较新版本已经存在则重新读取，不把早先写入回执当成本次现状。
