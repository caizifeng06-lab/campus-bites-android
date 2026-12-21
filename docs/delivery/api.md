# 0.6.0 接口变更与回退

沿用 [v2 基线](../050/contract-v2.md) 的服务端会话、修订号和错误结构。调试包只连接隔离 HTTPS，使用 [演示入口](demo.md) 创建临时库。旧版客户端的读请求和未填写的档案字段继续兼容。以下内容按实际开发情况追加，不代表正式服务已升级。

|调用方与操作|请求约束|响应与分页|失效与恢复|
|---|---|---|---|
|游客及本人读取目录|GET /v1/menus、/v2/offers/{id} 或 /v2/compare，指定校区、日期、餐次|目录原分页不变。referencePriceCents 单列。verifiedAt、expiresAt 与 supplyState 表示本次核实。placeId 标识分店，无法核实窗口时 windowId 为空|同名跨窗口证据不符、缺价和过期只显示参考。混合版本或分页冲突重新加载|
|本人建档与撤销|POST /v2/me/profile，requestId、base、data。跳过仅传 onboardingState 为 skipped，保存为 completed。strictNoSpice 为布尔值|读取 /v2/me 返回本人最新档案及版本。原 spice 仍是软性偏好。名次使用 effective.strictSource 区分来源|未知提交查询 /v2/me/requests/{id}。409 重新读取，退出清空草稿与内存图。撤销通过 /v2/me/undo 指向原请求|
|游客或本人按店找菜|POST /v2/directory，沿用选餐校区和本餐条件，kind、q、onlyActive、onlyImages、maxPriceCents 等限定搜索。传 placeId 查店内|items 为分店或店内菜，total、version、nextCursor，limit 1–100。门店按稳定 ID 分页。available、matched、pending 和 minPriceCents 分开。个人匹配不改变全店总数|换号、供给到期、撤图或条件变化后不复用游标。409 从首页重新加载，404 返回列表|
|查看菜图与历史餐次|GET /v2/media/{offerId}/{revision}/{sha256}。原图与变体需逐一符合授权，客户端选足够宽的最小原有变体|媒体附 offerId、作者、来源、期限、许可。餐次读取时动态投影当前许可。所有图仅在内存中使用|撤图、过期或关闭策略后 404，保留菜名、窗口和价格。未授权图不自动换成其他照片|
|学生投稿、撤回和举报，维护者复核|/v2/media-changes 及其详情、review、withdraw，/v2/media-missing 按校区授权。详见[媒体契约](catalog-server.md)|本人及校区授权范围内最近 200 条。提交核实供给号与修订，授权原图和小图合计不超过 1 MiB|未登录要求认证，禁止自审。拒绝授权不传图。版本冲突重新读取，不用还原旧库恢复已撤销许可|

## 迁移与隔离核对

旧库升级前核实一致副本，旧删除回执优先，残缺账本返回 503。见 [US32 恢复测试](us32-server.md)。新档案字段在原分项表保存。媒体申请及变体通过增量表安装。只在临时库重演，历史隐私、个人反馈不得直接公开。回退前保留撤权与审核事件，无法核对时关闭相关展示，先在一致副本上复验旧读者。

[建档及来源](us06server.md) · [目录、照片与实测](catalog-server.md) · [控制台协作边界](../console/README.md)
