# 本人反馈试算

`POST /v2/preview` 使用学生登录会话。仅在 Android 业务接口开放。管理员网页无需也不应获得本人的用餐与口味详情。

## 读取与保存

- 新增试算发当前 context、offer、base 和 action，可携带 note、rating、keep。context 使用对应校区、日期、餐次、预算、限制、各数据版本与供给 revision。现有记录用 mealId，保留原就餐快照。无供给关联的手填餐不能按单道菜避开。
- 以下对照使用一个只读事务和同一批供给。请求不会写入就餐、感受、偏好或历史。手机的“就吃这个”是另外一次选择历史请求。只有实际确认才走独立的 meals 或 feedback 写入，沿用同一 requestId 的重试和回执查询。
- 读取失败不能沿用别的账号或过期版本。过期或 409 应刷新后重试，401 要求重新登录。不要用试算覆盖写入后的最新结果。

| 字段 | 用途 |
| --- | --- |
| before | A，当前实际状态 |
| recordOnly | B，保留该餐和感受，只把这餐的作用改为仅记录。编辑时消除原作用，不多记一餐 |
| after | C，保留 B 的同一餐，将作用改成拟保存的选择 |
| next | 结束本餐后的独立预测。编辑时为空，不参与前述同餐比较 |
| effect | version 为 1，含 mode（create 或 edit）、action、mealId、offer、summary、record、feedback、remainingLessOilSources |
| message | 保留旧客户端字段。当前版本等于 effect.summary |

record 比较 A 与 B，feedback 比较 B 与 C。各自包含 kind、message、index、from、to。index 是首个变化位置，首选为 1，第一个备选为 2。无位置变化时为 null。from 和 to 记录该位置的供给 ID、门店、窗口、规格及整数分价格，缺位时为 null。kind 可为 first、alternatives、excluded、unchanged、empty、insufficient。限制是否生效依据完整候选集，单一候选不解释为名次上升。

新客户端遇到旧服务同时缺少 recordOnly、effect 时只展示合并变化。仅缺其中一项、版本不明、供给或作用不符、首个变化位置错误时拒用试算。撤回某一条作用时只传该笔 mealId 和“仅记录”，保留其他来源、感受和独立避雷。保存回执允许暂缓选餐排序，个人页在缺排序快照时重新读取，不能按最后一餐猜测有效来源。

无需变更数据表。升级建议先更新服务，再更新客户端。回退可独立撤销任一侧变更。兼容测试见 [服务测试](test_feedback_effect.py) 与 [Android 试算测试](../app/src/test/java/cn/campusbites/VoluntaryFeedbackTest.kt)。
