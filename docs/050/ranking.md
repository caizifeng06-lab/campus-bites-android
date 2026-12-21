# 云端选餐与反馈试算

对应 #2、#3、#4、#6、#7、#38。选餐和试算共用服务端当餐目录、校区配置和请求内的同一数据库快照。结果中不含其他人的偏好或历史。测试菜单仅在 `server/test_ranking.py` 的临时库通过维护申请和审核建立。

## 请求与返回

`POST /v2/selection` 接收校区、业务日和餐次。用户身份由会话解析。匿名请求可试选、换批和替换，不能使用排除昨天或反馈试算。示例日期仅用于隔离环境，应用启动时从 `/v2/bootstrap` 读取服务器日期。

```json
{"campus":"粤海","day":"2026-12-21","period":"午餐","budget":15,"light":true,"strict":false,"exclude":["花生"],"place":"","yesterday":false,"skipped":[],"seen":[],"action":"rank"}
```

| 操作 | 约束 |
| --- | --- |
| rank | 先按资格筛选，按偏好得分降序、价格分与稳定 ID 升序返回至多三项。 |
| batch | 只在此次操作排除 seen。看完所有合格项提示重开本轮。 |
| replace | previous 指明刚售罄的供给。该项加入本餐 skipped，已浏览但未跳过的供给可以回来。只按是否明确同窗、价格分、ID 排序，缺少窗口信息时不按同窗处理。 |
| confirm | 另传 offer、revision 及 catalog_version、media_version、config_version。只复核原供给，拒绝过期或不再合格的选择，不写入就餐记录。 |

- 本餐预算是整数元。省略时依次读取本人常用值和运营默认值。显式传入与默认相同的金额仍记为本餐覆盖。地点省略时读取本人同校区常用地点，显式空字符串表示不限地点。
- 临时忌口与档案忌口取并集。缺乏明确不含的证据即排除。严格不辣须明确有「不辣」且没有相矛盾的「香辣」证据。档案不辣只降低辣味排序。无法解释的限制要求重新确认。
- 硬性条件先于排序。昨日排重仅认本人确认吃过的记录。带供给号的记录匹配原号及跨窗口同菜名、同类、同规格供给。手填菜名可附括号规格，未写规格时匹配该名称下的全部规格。
- `items` 每项含供给原字段、score 和 reasons。响应同时返回版本、服务器时间、effective、total、failures、message、ingredientHint 和 suggestion。effective 区分 budgetSource 的 meal、profile、default 三种来源，exclude 为本餐忌口，avoids 为生效并集。
- state 的 ok、pending、filtered、exhausted 分别代表可选、没有有效供给、条件无解、已看完。只有条件无解且加预算能增加候选时才返回 suggestion。priceCents 保留准确门槛，例如 1201 分，budget 表示能覆盖此金额的最小整元预算 13。须用户确认后再改变条件。网络错误由 HTTP 层另行提示。
- 前端须在切换餐次或业务日时清空旧选定、跳过和浏览集合。服务端按请求时的营业日和餐次复核，旧餐供给资格不能跨餐沿用。

## 确认、反馈与撤销

收藏和记餐携带 `context`，内容是原始选餐条件、目录版本、媒体版本、配置版本与供给 revision。收藏可指向待核实参考项。推荐记餐仍需通过当餐、价格和全部硬性限制复核。客户端使用原始条件，不把 effective.budget 一律当作显式覆盖。过期、版本变化或不再符合条件时返回 409，目标已撤下则返回 404。

`POST /v2/preview` 要求登录。提交 context、offer、action 与 keep，可选 rating、note。反馈 action 允许「仅记录」「只避开这道菜」「以后少油」或空字符串。返回 before 和 after 两次同菜单排名，另有结束本餐、重置至档案和默认预算后在同份供给上的 next 预测。keep 表示下一餐是否继续保留临时忌口。预览不写账。编辑既有餐时另传 mealId，next 为空，不重置当前餐。需确认后再调用本人接口保存或撤销。

重复「太油」只在达到云端 `feedbackThreshold` 次后返回 feedbackSuggestion，包含建议动作及来源餐号。阈值为 2 至 20 的整数，初始 2。调整阈值后下一次读取立即生效。确认少油前不调整偏好，撤回或删除关联餐后按剩余本人反馈重算。

## 复验

在仓库根目录执行 `python -m unittest discover -s server -p test_ranking.py -v`。方法名 `test_RANK_01_*` 至 `test_RANK_31_*` 对应两张追溯表中的 RANK-01 至 RANK-31。另覆盖已浏览与跳过的区别、匿名权限、预算来源、反馈阈值和撤销、旧确认、撤下及过餐。服务端用例不代替 S4 实机界面或 S5 双端验收。
