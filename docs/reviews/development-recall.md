# US08、US29、US30 凭图回看就餐记录

- 关联任务：#52 #59 #45 #8 #10 #56
- 用户任务：重登后找到上周喜欢的牛肉炒河粉，查看原价和当时的感受，切到收藏与推荐历史仍能辨认同一份菜。撤图后失效，换账号不带出原记录。
- 保留与风险：用户手填无可靠关联的条目保持文字。日期、价格和感受取原餐，图片只认服务器当前仍有效的同一供给。屏外预留位置，滑到可见区域才请求。
- 工程证据：先复现详情缺图，新增五个匹配及授权检查与一个滚动测试。kt-index-red.log 暴露测试类与文件名不一致，将两类测试分别存放后，recall-ui02.log 与 kt-index-green.log 中 Android 89 项和 Lint 通过，源方法与执行结果逐一匹配。journey-sweep01.log 出现本人分店号投影不匹配与开发中的图片区域检查缺失。回执保留原字段全等与两种图片地址失效断言，新增错店与手填无店号反例，ledger-mapping02.log 三项通过。补入像素检查后，journey-sweep02.log 共 74 项工具测试通过。
- 前后对照：pilot01/screens/pilot-return-cloud.png 有列表照片，pilot-return-same-meal.png 只有文字。pilot03/screens/pilot-return-same-meal.png 同样的重登、记录、详情步骤后，可以同时看图、菜名、窗口和成交 9 元。原始凭证与个人记录未写入测试日志。
- 设计与实装：pilot03/screens/pilot-return-cloud.png 保留紧凑的日期筛选。详情使用方形缩略图与并排文字，手动操作区未被挤出首屏。主屏为 1440×3200、560 dpi、字号 1.0。APK SHA256 为 6c24a02add7103541b48aba9c787521aa62912be0ec07919b7a3e077b034a8f2。
- 图片与演示：pilot03/tests/pilot.json 同一 APK 实测新装、撤销、再记、重登，有图、缺图与参考署名分开。recall-05-variants.log 临时服务复核上周日成交 850 分，现价 900 分，撤图后原图和缩略图均 404。
- 推荐与反馈：pilot03/tests/pilot.json 记餐后仍因近期吃过改推清汤抄手，预算剩 5.5 元。回看路径不追加餐次或把历史感受写成公开短评。
- 留存风险：recall01/tests/recall.json 同包隔离实测 17 张截图、10 段录像。从首页两次均 3 次点击打开上周日记录。recall01/screens/recall-journal-detail.png 显示原价 8.5 元及喜欢的感受，手填 6 元条目保持无图。recall-refresh-before.png 与 recall-refresh-after.png 对照，撤图后仅目标图消失，recall-after-detail.png 仍保留原价和感受。recall-other-journal-empty.png、recall-other-favorite-empty.png、recall-other-history-empty.png 均未带出前一账号的数据。仅开发复测，分级轮次独立复测。
- 工程结论：通过
- 体验结论：已审阅
- 真人试点：未验证
- 正式上线：未验证
