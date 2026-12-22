# US27、US06 服务端初建与回归

2026-12-22，基线 a418d11。开发阶段，不计正式轮次。以下为脱敏结果摘要。只使用合成身份、临时 SQLite 库、回环 HTTP 及固定七菜午餐，没有访问正式服务。

## 学生操作与保留项

学生注册后可以直接退出、跳过，或提交口味档案。再次登录和另一端读到本人最新设置。先前“偏好不辣”保持软偏好。明确要求不辣时，收藏、爱辣、本餐未勾选和先前打开的候选均不能绕过限制。保留请求号去重、本人修订冲突和独立字段撤销。

## 先测到的偏差

- US27-01、US06-01、US06-03。原档案响应无 onboardingState 和 strictNoSpice，无法区分未选择与跳过。
- US06-02。原 effective 未区分档案排除、本餐排除、明确反馈的来源。
- US06-04。向旧排序单测注入新增的档案明确不辣标记，仍设置爱辣并收藏宫保鸡丁。旧排序返回菜号 3、1、4，正确结果只有 1。旧接口本身尚不支持写入该字段。
- 最初四项新断言均失败。实现后定向四项通过，再追加跨会话注册、首餐、改档和旧候选复核的服务路由测试。

## 契约变化

- GET /v2/me 与 /v2/me/profile 的 profile、POST /v2/me/profile 的 result 和最新回执投影增加 onboardingState、strictNoSpice。空字符串与 false 为未选择默认值，不在首次读取时写库。用户可提交 skipped、completed 和布尔值。撤销可恢复未选择。新字段沿用云端分项账本，无表结构变更。旧快照六字段迁移及读回断言保持不变。
- POST /v2/selection 返回 effective.strict 与 strictSource。档案明确限制优先，来源 profile；只有本餐限制时来源 meal；均无则 default。effective.profileLikes、profileSpice、profileAvoids 表示自填条件，lessOilSources 列出明确同意少油的本人餐记录编号。待确认建议仍通过 feedbackSuggestion.action 和 sources 表达，重复意见不自动改变排序或档案。游客不含任何他人来源。

## 隔离复测

运行 python -m unittest discover -s server -k onboarding -k profile_hard -k confirmed_meal -v ，5 项通过。覆盖取消后重登、跳过、丢失响应重放、游客和旧会话被拒、同号双端、改档冲突、清除与撤销、跨账号拒读、旧软偏好兼容、临时条件叠加、建议与来源删除。真实服务路由的两会话测试中，先按爱辣首选 3，另一端设明确不辣后仅余 1。对旧菜号 3 的记餐返回 409，餐账为空。撤销限制后首选恢复为 3。

运行 python -m unittest discover -s server -v ，122 项通过，耗时 29.193 秒。git diff --check -- server 通过。python tools/experience.py start 已运行，check 提示本次并行开发尚缺体验记录。Android 安装、视觉与真实双设备检查由主负责人继续。未进行真人试点、生产发布或对外联调。
