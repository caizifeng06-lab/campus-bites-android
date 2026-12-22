# 2026-12-22 · 控制台联调复核

- 关联任务：US31 [#42](https://github.com/caizifeng06-lab/campus-bites-android/issues/42)、[体验总单 #50](https://github.com/caizifeng06-lab/campus-bites-android/issues/50)、[US05 #5](https://github.com/caizifeng06-lab/campus-bites-android/issues/5)、[US16 #16](https://github.com/caizifeng06-lab/campus-bites-android/issues/16)、[US25 #59](https://github.com/caizifeng06-lab/campus-bites-android/issues/59) 和 [US26 #60](https://github.com/caizifeng06-lab/campus-bites-android/issues/60)。
- 用户任务：审核人员在授权校区核实供给、照片和举报，区分店铺与菜品，确认改价影响。学生刷新获得新目录，原餐费保持不变。账号管理员另行管理授权。
- 保留与风险：保留原工作台主导航、图文队列和价差对照，静态站点演示单独保留。风险集中在跨校访问、重复写入、过期凭据、自审、过时版本及图片撤销后的残留。
- 工程证据：Node 24.22.3、Vite 7.3.8、Vitest 4.1.12。vue-tsc、Vite build、5 项单元通过（cb-web-build.log）。Edge 浏览器 16/16 通过，含 6 项静态回归与 10 项服务联调（cb-web-verified.log）。Python 管理专项 34/34 通过（cb-web-admin.log）。隔离 HTTPS 与浏览器同库重读通过（cb-web-smoke.log）。
- 前后对照：图文临时库中宫保鸡丁原价 12.00 元，工作台显示只有一项待审。审核前从移动端 HTTPS 接口读到 12.00 元，异人审核后重读为 13.50 元。固定库另测番茄滑蛋饭，原账 10 元不变，目录批准后 11 元，驳回后仍 11 元，并发先到 14 元，迟交的 13 元被拒。
- 设计与实装：保留既有网页布局并增加管理入口。Edge 1440×950，dashboard.png 显示 34 道校内供给、当餐供应 28 道，首行直接对比 12.00 和 13.50 元。price.png 的抽屉同时列出处所、申请证据、原价、新价、当前修订和配料信息。config.png 展示修改前后的公告。
- 图片与演示：catalog.png 展示六道不同缩略图，nearby.png 和 supply.png 含缺图占位。图片测试创建仅含测试文字的图卡，授权复核后服务读图 HTTP 200，原作者撤销后同一地址 404。未使用个人照片。实际入口见[本机说明](../../console/README.md)。
- 推荐与反馈：窗口热度按同一食堂分别统计。activity.png 中三个窗口浏览人数为 12、15、18，当日确认吃过为 5、6、7。heat.png 的低样本只显示“样本不足”。网页未将热度解释为等候时间，推荐排序和用户反馈由移动端另验。
- 留存风险：这里验证浏览器和移动端接口共用临时库。US31-04 的实际 APK 操作、双端启动器的设备生命周期与外部模型调用另验。常用策略表单覆盖默认预算、推荐数量、回顾天数、反馈门槛、核实有效期、评价趋势天数、评价权重、收藏权重和公告，未将所有底层策略开放成编辑器。未全量遍历目录迁移、定时发布及申诉分支。静态站点、生产库与日常设备均未修改。
- 工程结论：通过
- 体验结论：已审阅
- 真人试点：未验证
- 正式上线：未验证

## 按用户故事复查

| 条件 | 操作及判定 |
| --- | --- |
| US31-01 | 登录两个校区、普通审核员和账号授权人员。限制校区和菜单，普通维护者不显示用户权限。停用、重新启用学生账号。浏览器请求未访问个人账本。 |
| US31-02、US05 | 复核价格与当前版本，售罄后重新核实菌菇汤面 9.50 元并提交主食依据。周边参考价经独立审核后仅在周边查询可见。新增地点经过差异预览和第二名审核人确认。配置预览、独立发布、历史恢复草稿和撤回单独验证。 |
| US31-03 | 自审与跨校审核被拒。模拟 401 后退回登录且无旧数据，403 后举报表清空。丢弃配置草稿写成功的首次响应，观察到两次请求复用同一请求号，同一草稿由另一账号发布。 |
| US31-04 | 固定库由学生接口记餐、改价，网页审批、接口重读。图文临时库再用独立 HTTPS 和浏览器访问同库。两项均未操作模拟器，不据此单独签收 APK。 |
| US25、US26 | 学生提交含联系信息提示的待审文本，维护者查看时未显示账号，隐藏后公开接口未出现该文本。周边列表分列店铺与菜品评分。 |

## 失败与复测

1. 新增检查起初找不到窗口热度。接入授权会话、汇总和窗口切换，补充食堂选择框的无障碍名称。固定库和图文库分别检查低样本与有数据两种状态。
2. 草稿撤回后页面返回默认页，目录日志被其他记录挤出首屏。保留配置申请页，并按资源筛选操作日志。
3. 无关菜品先更新目录后，价格反向申请错误要求修订号相邻。服务端与网页改用采纳时的实际修订，核对当前修订和原始基准。浏览器实测香菇滑鸡饭 14.00 → 13.50 → 14.00 元，回退仍由异人确认。
4. 格式化后图片抽屉的多行关闭表达式导致构建失败和首页无法加载。改为命名函数，重跑类型检查、打包和浏览器套件。

## 证据与入口

运行命令见[控制台说明](../../console/README.md)。浏览器脚本见[既有用例](../../console/tests/console.spec.ts)、[新增用例](../../console/tests/service.spec.ts)和[同库试验](../../console/smoke.py)。原图与日志保留在仓库外的私有目录 `console-audit`，未写入口令、令牌、学生私人记录或外部订单截图。

| 文件 | SHA-256 |
| --- | --- |
| activity.png | 5cc517bc0402aaf185ab5eb663267cbda8fec89e69c64332a3b1073dd49db9bb |
| catalog.png | 8b3959cd5ab34b7ddcfd1604294b264ec034c8481022bb1e6606c013f313467f |
| cb-web-admin.log | 9099e7bf44ed013d0790ac78bdb2ea3e9f6bbae48bdd137b830e54e1122e95db |
| cb-web-build.log | a10e4626fb406aa3ffc95e8caa80bdc5756e619d55732560c1dc92ff7a94d7b9 |
| cb-web-smoke.log | 4f756b742af859ff2f74acf32a9be95c02580c75c7d310586fe222259e009281 |
| cb-web-verified.log | 045de1a8ae66950f8e11b8c22e0e02385c53fa31e614d45028a75c073862d0a6 |
| config.png | 8fa01b15e01afa2dd308dfe02a430b40d9a50b244eb96360ceba7c6a66bc867e |
| dashboard.png | a68f425cac93e2c80ba4c00fb93961e3170cb46c94a56ef87586667a097881ba |
| heat.png | bdcb0690717e7f851ee10c1fdd3acbb067804b1689640323772a0e76752138f0 |
| nearby.png | ae8702aa66a63d8c34fa27ac887fb7b5dfca47c3df2cbed1cb128e120d0ce2c2 |
| price.png | b32c020bc4aaf4d58619ea731746a3ba3e1167ddcc241a84768d0f5372f3ed54 |
| supply.png | 4584c26664f6c0b22747e555153c892891b46dbc0e6179cc92d6d239826cdae4 |

## 手机和网页实装补证

过渡构建 a03c31e2 的 final/tests/cross-device.json 与 final/screens/web-diff.png、web-updated.png 配套。实际 APK 按 10 元记录番茄滑蛋饭，提交 11 元更正。Edge 审核差异，手机重查已采纳，新详情 11 元。历史详情 10 元，SQLite 相应 1000 分，目录只增加一个版本，审计可查。总计手机端 12 次点按和一次滑动。此前端口 5191 被另一轮测试占用的中止保留在 pilot2，未计入成功。

交付构建 f7095b18 通过 tools/dual_demo.py --smoke 的同库启动自检。网页服务返回成功后，实际进入游客首页。dual/screens/launch-guest-first.png 可见默认主菜与首个备选，图片请求分别为 1920 与 500 像素宽，均返回 200。本次入口检查不等同于在该包重跑所有改价步骤。
