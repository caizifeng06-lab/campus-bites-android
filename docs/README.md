# 食间项目文档

**当前应用 0.2.0** · 2026 年 12 月 21 日 · [项目首页](../README.md) · [首轮迭代 PDF](course/食间-首轮迭代记录.pdf) · [全部 Issues](https://github.com/caizifeng06-lab/campus-bites-android/issues)

准备提交课程资料时，先看[填写与提交清单](course/填写与提交清单.md)。接手开发时，从[24 条故事和 96 项验收条件](course/用户故事与验收.md)查编号，再看[当前设计与实现](course/当前设计与实现.md)及[逐项测试证据](course/测试证据.md)。

## 一　课程交付物

| 考核项 | 可编辑稿 | 在线预览 | 首轮更新与待补证据 |
|---|---|---|---|
| 需求分析 20% | [1 号 Word](course/1.食间-用户故事文档.docx) | [用户故事 · 14 页](course/1.食间-用户故事文档.pdf) | [进度及验收](course/用户故事与验收.md)，补真实访谈、实际成员、排期及验收结论 |
| 产品功能设计 20% | [3 号 Word](course/3.食间-产品功能设计.docx) | [功能设计 · 11 页](course/3.食间-产品功能设计.pdf) | [四页渲染](previews/overview.png)和[交互对照](course/当前设计与实现.md)，设备照片或截图另补 |
| 系统设计实现 30% | [5 号 Word](course/5.食间-系统设计与实现.docx) | [系统设计 · 9 页](course/5.食间-系统设计与实现.pdf) | [实际架构、数据库和接口](course/当前设计与实现.md)，补端到端联调与最终提交号 |
| 软件测试 10% | [7 号 Word](course/7.食间-白盒黑盒测试文档.docx) | [白盒黑盒测试 · 11 页](course/7.食间-白盒黑盒测试文档.pdf) | [49 项自动化结果](course/测试证据.md)，补设备验收、缺陷与复测 |
| 项目答辩 20% | [可编辑演示脚本](course/答辩与演示.md) | [首轮记录 · 2 页](course/食间-首轮迭代记录.pdf) | [迭代评审](course/forms/迭代评审.csv)，补真实演示、教师意见和处理结果 |

**版本说明**　四份 Word 与对应 PDF 是首版课程稿，保留当时的设计和验证范围。5 号稿包含 0.1.0 单机原型和后续多人设计，7 号稿中的 22 项是早期测试子集。0.2.0 以[首轮记录](首轮迭代.md)及本目录的当前实现和测试证据为准。文档版本 1.0 与应用版本分别管理。

## 二　填写与验收

| 何时使用 | 表格 | 填写重点 |
|---|---|---|
| 整理过程材料 | [成员与贡献](course/forms/成员与贡献.csv) · [修订记录](course/forms/修订记录.csv) | 两位成员的实际工作、证明材料、作者与复核记录 |
| 评审需求 | [需求访谈](course/forms/需求访谈.csv) · [用户故事登记](course/forms/用户故事登记.csv) | 访谈来源、24 个编号、处理人、创建人、预计日期 |
| 核实菜单 | [现场菜品核实](course/forms/现场菜品核实.csv) | 30 行，记录餐次、价牌、供应、原料信息和复核结果 |
| 验证功能 | [逐项验收](course/forms/逐项验收.csv) · [设备验收](course/forms/设备验收.csv) · [缺陷复测](course/forms/缺陷复测.csv) | 96 项需求条件、12 个设备场景及缺陷复测证据 |
| 组织试用 | [首轮试用方案](首轮试用.md) · [统计脚本与 3 张试用表](../study/) | 对照任务、菜单核实耗时、7 天观察后回访 |
| 每轮汇报 | [迭代评审](course/forms/迭代评审.csv) · [答辩提纲](course/答辩与演示.md) | 版本、演示路径、贡献、反馈和下一步复测 |

填写人员和访谈内容前，按[副本准备方法](course/填写与提交清单.md)保存到本机私有目录。公开仓库不放教师原始试卷、含示例姓名的空白模板、学生个人资料或未脱敏的试用记录。课程要求及对应字段已整理进清单。

## 三　从调研到实现

| 资料 | 用途 |
|---|---|
| [选题调研原稿](选题调研原稿.md) · [竞品证据](竞品证据.md) | 原始问题、校园方案、竞品、换口味、识别、分享、合餐、MCP 和跨平台比价的设想及来源 |
| [产品与技术方案](产品与技术方案.md) · [课程验收与迭代计划](课程验收与迭代.md) | 立项阶段的选型和方案。原 B01 至 B07 为规划编号，现按 US01 至 US24 追踪。测试稿中的 B01 至 B06 是黑盒用例 |
| [视觉方向](design/iteration-1.png) · [选餐](previews/home.png) · [发现](previews/campus.png) · [周边](previews/nearby.png) · [空结果](previews/empty.png) · [记录前](previews/journal.png) · [记录后](previews/journal-after.png) · [我的](previews/profile.png) | 区分 AI 设计参考和 Robolectric 实际代码渲染。食物图片为品类示意 |
| [校内来源](校内数据.md) · [校内 JSON](../app/src/main/assets/szu.json) · [周边来源](周边数据.md) · [周边 JSON](../app/src/main/assets/nearby.json) | 325 条校内记录、220 条周边记录。历史资料和教学样例分离，尚未现场核价 |
| [Android 模块](../app/src/main/java/cn/campusbites/) · [本地服务](../server/README.md) · [测试源码](../app/src/test/java/cn/campusbites/) | 安装、账号演示、复测及问题定位 |

![食间 Android 页面预览](previews/overview.png)
