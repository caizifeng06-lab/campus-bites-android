# P0 发现页周边数据补验

- 关联任务：[#53 默认演示缺少周边商家](https://github.com/caizifeng06-lab/campus-bites-android/issues/53#issuecomment-7933623315) · #35 #52 #54 · US28
- 用户任务：学生在粤海打开周边商家，浏览门店、进店查看参考菜单，按外卖线索和图片筛选。切换丽湖后应只看到该校区的历史线索。
- 保留与风险：保留有图的校内推荐、15 元预算和当餐资格。商家资料、旧报价和外卖报道可能过时，必须标明参考状态。禁止用同名菜为无图菜品补图。
- 工程证据：497103f 演示库原始查询只有 36 条校内数据。nearby-fix/red.log 中粤海、丽湖和配送线索分别为 0。补入目录后，原试点总量断言暴露出只统计校内的问题，现分别核对校内 36 条、周边 220 条和合计 256 条。final.log 6 项、pilot-green.log 及 scope-green.log 各 1 项通过。改动演示建库脚本也会触发体验记录检查。
- 前后对照：同一个隔离 APK，SHA256 为 a00b7facc3f1fe7cd5edf0c241a14bdd4e7e387377db0780cf43cee91000eca5。在临时库只补周边种子、来源和已授权绑定，未重建用户数据。刷新后实际窗口从原来没有门店变为可见负海拔咖喱和加贺日本料理等门店。新启动的独立演示库另查粤海 44 家 116 条，丽湖 36 家 104 条，全部待核实。另有 17 条配送线索，涉及 10 家商户。
- 设计与实装：保持原卡片、价格和来源布局。单独新建 API 35、1440×3200、560 dpi、字号 1.0 的临时设备，在修改后的 demo 服务上用游客浏览。14 次点按，35 次请求均成功。原图在本地 nearby-fix/ui01/screens 下。yuehai.png、lihu.png、menu.png、delivery.png、images.png、campus.png 分别核对校区、进店、筛选和切回食堂。店名搜索和跨页数量在服务测试中核对。
- 图片与演示：nearby-fix/ui01/screens/home.png 仍显示牛肉炒河粉。menu.png 的香料辣鸡咖喱饭有同款参考，炸小鸡咖喱饭保留缺图占位。周边有 40 个有效绑定，隔离的 3 个示意不公开。重新导入不会恢复已撤图，旧地址失效。定向验证包含高清图、缩图回退和撤回。
- 推荐与反馈：校内午餐仍有 30 道在供，16 道有图。粤海游客预算 15 元，候选保持 23 道，13 道有图。nearby-fix/pilot-green.log 中排除配料、低预算无解、同窗口替换及撤销通过。周边条目不参加当餐推荐。
- 留存风险：历史商家可能停业，菜品、门店图片和配送需现场复核。原验收仅查到入口和校内门店，遗漏了周边空目录。此为用户反馈后的增补，未重新执行整轮。US11 熟悉口味和渐进式尝鲜仍在 P1。
- 工程结论：通过
- 体验结论：已审阅
- 真人试点：未验证
- 正式上线：未验证

## 定向复核

```powershell
python -m unittest discover -s tools -p test_demo_catalog.py -k nearby -k scope_and_walkup -k https_guest -k period_and_day -k hero_resolution -v
python -m unittest discover -s tools -p test_pilot_journey.py -k synthetic_lunch -v
python -m unittest discover -s tools -p test_experience.py -k test_scopes -v
python tools/demo_catalog.py --catalog demo
```

按[隔离演示](../delivery/demo.md)的第 5 步检查两个校区的实际列表。
