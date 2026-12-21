# 食间 0.5.0 候选版交接

[验收目录](README.md) · [干净检出与独立复验](review.md) · [服务端](../../server/README.md) · [总单 #46](https://github.com/caizifeng06-lab/campus-bites-android/issues/46)

本页记录 0.4.0 的复现结果、0.5.0 开发复测及课程稿更新范围。候选提交、APK 摘要和 25 项检查结论以同一次干净检出的最终报告及 S0 至 S5 清单为准。独立审查、正式部署、现场试点分别记录。

## 版本摘要

- **数据来源**。服务端管理菜单、价格、地点、窗口、别名、图片授权、运营配置和推荐参数。应用启动和刷新读取当前版本。历史资料导入 545 条，校内 325 条、周边 220 条。其中 231 条有参考价、314 条缺价，初始当餐核实为 0。参考价不能直接产生供应资格。
- **入口和权限**。登录、注册、游客访问分开。游客受限操作先进入登录，取消返回原页面，成功后核对身份、供给与修订。发现变化时中断过时操作。个人资料仅绑定会话中的 UID。
- **使用过程**。选餐显示条件来源和核实依据。发现支持检索、比较、图片来源和纠错。记录区分确认就餐、偏好、反馈与报告回查。我的集中管理个人资料与有权查看的申请。维护者在授权校区审核他人申请。
- **更新与恢复**。分项写入使用资料版本与请求号。未收到成功响应时先核对回执，过期写入要求重读。退出、换号和进程结束清理内存会话。旧版离线菜单、设备业务副本和整包同步入口退役。

## GitHub 问题与代码证据

下列提交为开发里程碑，只用于追溯。最终验收使用完整候选提交号，问题开闭状态以 GitHub 实际记录为准。

| 任务 | 变化与开发记录 | 复核检查 |
| --- | --- | --- |
| [#49](https://github.com/caizifeng06-lab/campus-bites-android/issues/49)、[#48](https://github.com/caizifeng06-lab/campus-bites-android/issues/48) | `02cb1c1` 冻结[设计判据](design.md)、原型、回归映射及失败退出机制 | BASE、DESIGN、RUNNER |
| [#47](https://github.com/caizifeng06-lab/campus-bites-android/issues/47)、#1、#36、#37 | `e047bd0` 导入历史资料，拆开目录、媒体与配置版本，见 [S1](S1.md) | MIG、MEDIA、BOOT、CONSIST |
| [#39](https://github.com/caizifeng06-lab/campus-bites-android/issues/39)、[#38](https://github.com/caizifeng06-lab/campus-bites-android/issues/38)、#2、#4、#5、#7 | `2116c66` 固定契约，`795b1b0` 实现账本、推荐、反馈试算和校园审核，见 [S2](S2.md) | AUTH、PRIVATE、RACE、RANK、REVIEW |
| [#34](https://github.com/caizifeng06-lab/campus-bites-android/issues/34)、[#9](https://github.com/caizifeng06-lab/campus-bites-android/issues/9) | `621fe1f` 替换 Android 旧存储和身份流程，见 [S3](S3.md) | UPGRADE、ENTRY、GUEST、NODISK |
| [#6](https://github.com/caizifeng06-lab/campus-bites-android/issues/6)、[#3](https://github.com/caizifeng06-lab/campus-bites-android/issues/3)、#48、#8、#12、#13 | `c6ed3de` 四页联调，重跑档案、售罄、就餐和空态操作，见 [S4](S4.md) | PREF、SWAP、RECORD、EMPTY、UI |
| [#40](https://github.com/caizifeng06-lab/campus-bites-android/issues/40)、#49 | `f58a706` 补充开发区复验入口。候选版另查双端、异常与包内容 | PAIR、FAULT、SUITE、HANDOFF |
| [#10](https://github.com/caizifeng06-lab/campus-bites-android/issues/10) | [真人试点方案](../首轮试用.md)与现场维护成本需另外采集 | 待试点，自动化无法判断真实效果 |

## 两轮缺陷复测

**第一轮 · 0.4.0 复现**。固定提交 `1beef199e448b22560f57f55f451a0be9cc72ec7`。原 79 项 Android 和 15 项后端测试通过。独立追加的 12 项补测有 8 项符合原断言、4 项失败，小屏另测 1 项。复核 `artifacts/BASE/reproduced.json`、`artifacts/BASE/results/TEST-cn.campusbites.AuditTest.xml` 和[补测清单](audit-trace.csv)。BASE 的通过表示旧问题按预期重现。

**第二轮 · 0.5.0 开发复测**。[Android 脚本](../../tools/choices_ui.py)在隔离 HTTPS 和合成午餐数据上操作真实界面，将可见文本、推荐顺序、有效条件和个人状态交叉核对。下表是 S4 的开发观察，提交候选版前仍须在同一候选构建复跑。

| 旧断言与输入 | 第一轮观察 | 第二轮观察及判定 | 证据相对 artifacts 的位置 |
| --- | --- | --- | --- |
| A1，第 68 行。12 元、清淡、避花生，加“家常” | 回到 15 元，清淡关闭 | 临时预算仍为 12 元，清淡与花生限制继续生效。地点、午餐及跳过集合不变 | PREF/PREF-03-skip0.png、PREF/PREF-03-skip1.png |
| A2，第 133 行。撤销上述档案修改 | 预算 15 元，清淡和临时花生均丢失 | 只撤销“家常”。对照已跳过与未跳过两组，原临时条件均保留 | PREF/PREF-04-skip0.png、PREF/PREF-04-skip1.png |
| A3，第 141 行。常用预算设为 18 元 | 档案已为 18 元，首页仍是 15 元 | 未手调的首页跟随 18 元。手调 12 元或显式选定旧默认 15 元时保留该金额，并标注仅本餐 | PREF/PREF-05-budget-None.png、PREF/PREF-05-budget-12.png、PREF/PREF-05-budget-15.png |
| B，第 59 行。15 元换批后 03 号香菇滑鸡饭售罄 | 只剩 06 号黑椒牛柳饭 | 先返回同窗口 10 元番茄滑蛋饭。若两道都已明确跳过，提示换到其他窗口 | SWAP/SWAP-10-seen.png、SWAP/SWAP-10-back.png、SWAP/SWAP-04-other.png |

进一步核对 `PREF/details.json` 与 `SWAP/details.json` 的界面观测和选择响应。清淡、避花生、15 元时跳过番茄只剩 14 元香菇。下调到 12 元后无解，撤销跳过可找回 10 元菜。另一个双跳过场景的合成菜单含 18 元鲈鱼，仍可建议调价。增加海鲜限制后才无可行调价。两组都不得自动涨价。相关截图见 `SWAP-06-budget.png`、`SWAP-06-undo.png`、`SWAP-03-empty.png` 及 `SWAP-03-no-price-fix.png`。

## 课程 1、3、5、7 号稿更新范围

已按仓库内原稿目录核对。以下为后续提交副本的修订清单，未改动原始 Word、PDF 和表格。章节、页码按原稿定位，重排后需要更新目录、图号、交叉引用和修改记录。

| 稿件与定位 | 应更新内容 | 可核对的材料 |
| --- | --- | --- |
| [1 号用户故事](../course/1.食间-用户故事文档.docx) 第 3–7 页 US01–US10 | 为 US01、05 加入当餐核实与校区审核。US02、03、06、07 补临时覆盖、换批和无解。US04、08 加反馈确认和撤销。US09 由手动同步改为登录读回、权限拦截、冲突和删除防复活。US10 保留试点状态 | [原 24 条故事](../course/用户故事与验收.md)、[验收表](../course/forms/逐项验收.csv)、PREF、SWAP、RECORD、PAIR |
| 1 号第 8–14 页扩展故事 | US12 对比与主动复制、US13 口味报表按实际现状核对。US24 外卖搜索线索不能视为实时跨平台比价。分享、识别、多人协作等未验收范围保留规划标识 | [故事登记](../course/forms/用户故事登记.csv)、UI、RECORD |
| [3 号产品设计](../course/3.食间-产品功能设计.docx) 第 3–6 页 1.1–1.4 | 在首页前补欢迎、独立登录注册和受限返回。替换选餐、售罄、档案、反馈、目录与纠错界面。注明输入条件、加载与空态、失败恢复、身份和可撤销范围 | [交互说明](design.md)、ENTRY、GUEST、PREF、SWAP、EMPTY 和 UI/matrix.json 对应截图 |
| 3 号第 7–11 页 1.5–1.9 | 给扩展设计保留规划标识。报告中把原型和实际 Android 截图区分，附对应版本、尺寸、字号和复验步骤 | [原型](design.html)、[四页复核](S4.md) |
| [5 号实现](../course/5.食间-系统设计与实现.docx) 第 3–6 页第 1–4 章 | 将单机和拟建模型改为 Compose、内存状态、HTTPS、WSGI、SQLite 分层。更新服务端资格判定与排序、稳定供给编号、窗口代次、媒体与配置版本、UID 分项账本和事务边界 | [字段对照](old-to-new.csv)、[账本](ledger.md)、[推荐](ranking.md)、[媒体](media.md) |
| 5 号第 7–9 页第 5–7 章 | 将拟定接口改为实际契约。删除离线队列与自动重传作为当前实现的说法。画出确认、断流查回执、冲突重读和审核时序，补候选提交号、包摘要与构建环境 | [接口契约](contract-v2.md)、[升级说明](S3.md)、RACE、PAIR、FAULT、SUITE |
| [7 号测试](../course/7.食间-白盒黑盒测试文档.docx) 第 3–6 页 1.1 | 旧版 Selector 的图和圈复杂度 10 留在历史案例。按本版 [ranking.py](../../server/ranking.py) 的 `_unavailable`、`_exclude`、`select` 分别重画流程与控制流，注明短路条件、独立路径、条件组合和对应测试。不得沿用旧复杂度 | [原测试映射](trace.csv)、[规则测试](../../server/test_ranking.py)、RANK |
| 7 号第 7–11 页 1.2 | 更新有效与无效等价类，补限制来源、未知配料、售罄、两端改价、网络中断和旧写入。按前置、输入、预期、实际、版本、截图、结论记录两轮复测。旧 22 项已在旧套件内，避免重复加总 | [缺陷复测表](../course/forms/缺陷复测.csv)、[设备验收表](../course/forms/设备验收.csv)、BASE、S4、S5 |

[填写与提交清单](../course/填写与提交清单.md)中成员身份、真实分工、评审日期、访谈、现场核价、试用记录和教师意见均需按实际情况处理。课程签收不能仅由自动化通过数推断。身份信息、原始访谈、订单、密钥和数据库均不随公开仓库交付。

## 迁移、回退和已知风险

1. **公开资料**。按[公开迁移说明](migration.md)冻结旧输入、制作一致的 SQLite 隔离副本、预览和逐行对账，核对外键、删除标记、窗口代次和重跑新增数。把 [90 个参考对象与 116 个绑定](media.md)同 7 个隔离示意和 422 个缺图项分开统计。撤图后复查旧地址失效。重启服务时应能脱离应用工程读取已迁入的数据。
2. **私人资料**。按[旧云端迁移](private-migration.md)冻结旧写入，以 UID、版本与删除回执核对。排除测试身份，单列异常与孤立条目。迁入后逐项复读，并以重跑、删除、旧请求和第二设备覆盖尝试验证。设备未上传的资料无法自动找回。旧版覆盖安装时取消清理应保留原文件，只有二次确认后才放弃。
3. **回退**。未提交的故障事务回滚后重做预览。已有新写入时保留账本、请求号、审计与删除版本。在隔离副本比较，按当前修订重新审核价格或发布媒体、地点和配置的回退记录。禁止直接恢复旧库、重开整包写入或把已删除资料复活。Android 降级不能恢复已放弃的设备资料。
4. **服务与发布**。[公网只读采样](public-status.json)当时健康检查和菜单返回 200，匿名初始化和两校区午餐目录返回 401。该记录不代表当前线上状态。正式部署前由管理员核实路由、权限、数据库切换、证书与网关限流。本轮未改写正式库或使用正式签名，未发布正式版本。
5. **效果边界**。自动验收使用合成数据与 API 35 模拟器。按屏幕尺寸、字号、焦点和辅助标签检查，不代表实体设备、真人读屏体验、校内实时库存或过敏安全。现场核实一个食堂两个窗口 20–30 道菜、招募 5–10 人试用仍属计划。实际配料须向窗口确认。

## 独立审查资料

先保留原证据目录，只在新的干净检出中复跑。[复验说明](review.md)列出环境和执行方式。以下相对路径以 `build/acceptance/` 为根。若报告、附件、哈希或目标提交不一致，将对应项列为未验证并说明缺口。

| 材料 | 重点核查 |
| --- | --- |
| `artifacts/HANDOFF/report.md`、`artifacts/HANDOFF/index.html` | 最终报告、逐项观测、截图和日志导航。与 [25 项原清单](../../tools/contract.json) 对读 |
| `S0.json` 至 `S5.json`、`progress.json`、`history/` | 同一 40 位提交、源码摘要、命令退出状态、零跳过、失败与重跑历史、文件摘要 |
| `artifacts/candidate.apk`、`artifacts/SUITE/audit.json`、`artifacts/SUITE/test-ids.json` | 版本 0.5.0、versionCode 5、候选 APK 哈希、签名、测试明细和设备已装包一致性 |
| `artifacts/SUITE/debug/`、`artifacts/SUITE/release/` | 分别核对签名调试包、未签名正式配置。复查清单、网络配置、DEX、旧菜单图片与数据库残留。正式配置只做审计 |
| `artifacts/UPGRADE/`、`artifacts/ENTRY/`、`artifacts/GUEST/`、`artifacts/NODISK/` | 对照覆盖、取消、深链、登录中变价、内存会话、断网和进程终止证据。检查安装包以外的应用目录与日志 |
| `artifacts/PREF/`、`artifacts/SWAP/`、`artifacts/RECORD/`、`artifacts/EMPTY/`、`artifacts/UI/` | 复跑上述四项和三宽三字号矩阵，核对 `details.json`、`http.json` 和 PNG。查阅就餐确认、反馈撤回、报表修订与异常恢复 |
| `artifacts/CONSIST/`、`artifacts/PAIR/`、`artifacts/FAULT/` | CONSIST 使用两台模拟器上的只读探针。PAIR 和 FAULT 须使用两个独立安装的 Android 客户端连接隔离 HTTPS，分别验证审核前后、改价或关窗、同账号读回、旧版本冲突、断流和迟到响应 |

独立审查应逐项给出通过、失败或未验证，并注明复现步骤、实际观察和证据。只有同一候选提交的全部必要证据齐备后才可交给下一次审查。审查不触发正式发布。
