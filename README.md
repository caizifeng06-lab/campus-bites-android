# 食间 CampusBites

<!-- CampusBites:delivery -->
> [当前验收进度](https://github.com/caizifeng06-lab/campus-bites-android/issues/56#issuecomment-7923550075) · [GitHub 里程碑](https://github.com/caizifeng06-lab/campus-bites-android/milestones)
>
> [0.6.0 开发记录](docs/delivery/README.md) · D22 P1 整体验证与跨端改价 · P0 已记录 2 轮 · P1 已记录 0 轮 · P2 已记录 0 轮 · P1 整体验证通过（单列）。下文 0.5.0 部分保留为历史基线。
<!-- /CampusBites:delivery -->

**独立审计后专项整改**　[交付与复跑](docs/reviews/Audit-delivery.md) · [128 项复核范围](docs/reviews/Audit-scope.csv) · [双端启动](RunDual.cmd)。演示库与正式数据隔离。

[当前文档总目录](docs/README.md) · [下一版要求](docs/next/README.md) · [分级开发与自动合并](docs/next/执行规程.md) · [用户故事](docs/course/用户故事与验收.md)

**每次开发先读**　[项目规则](AGENTS.md) · [体验复盘 #50](https://github.com/caizifeng06-lab/campus-bites-android/issues/50) · [每轮体验验收](docs/体验验收.md) · [记录模板](docs/reviews/TEMPLATE.md)

开始前运行 `python tools/experience.py start`，提交前运行 `python tools/experience.py check`。工程验收、产品体验、真人试点和正式上线分别留证。

本项目的原创内容采用 [MIT + NO CLAUDE 许可（MITNC-1.0）](LICENSE)。第 2 条列明的 Anthropic 及其他排除对象不获授权。其他使用者可依照许可条款使用、修改、分发和商用。

第三方代码、依赖、[图片](docs/图片来源.md)、[校内数据](docs/校内数据.md)和[周边资料](docs/周边数据.md)各自适用原有条款。

面向深圳大学学生的 Android 选餐应用。选好校区、餐次和预算，可以查看符合条件的当餐菜品、换掉售罄项、比较价格，再决定是否记录这一餐。

**0.5.0 已合入主线** · [版本与验收目录](docs/050/README.md) · [复核交接与课程更新](docs/050/handoff.md) · [后端接口](server/README.md) · [开发总单 #46](https://github.com/caizifeng06-lab/campus-bites-android/issues/46)

送审提交 2f1d1da，合入点 3c6778b。隔离 HTTPS 工程检查和产品体验分别判定。复核发现首次建档、图片、理由和记餐仍需整改，未确认正式部署。候选资格、构建提交、签名检查、安装包摘要及逐项结论以同次完整验收报告为准。

## 如何使用

1. **登录、注册或游客访问**。每次冷启动重新选择身份。游客可以浏览、比较和临时选餐。点收藏、记录等个人功能时进入登录，取消可回原处。登录后重新核对价格、状态及版本，写入前还要确认。
2. **选餐**。在“调整条件”里设置预算、地点和本餐忌口。手调金额优先于常用预算。长期忌口始终生效，相关配料未知的菜也会被排除。“换一批”优先浏览未看过的菜。“卖完了，换一道”优先找同窗口，明确跳过的菜会继续排除。可撤销跳过。
3. **发现**。按菜名、地点、窗口等查看在线参考目录。留意规格、价格来源、核实状态和图片性质。当餐未核实时仍可查阅参考资料。遇到错误可提交纠错，授权维护者按校区复核。
4. **记录**。“就吃这个”只选定菜品。吃完后再点“确认吃过”，预览并保存。也可以手填记录。口味报表支持回查、修改和删除原始记录。
5. **我的**。管理长期口味、收藏、避雷、反馈来源和纠错进度。登录其他设备后，从服务端读取本人资料。断网时重试，未确认的写入需核对结果。

## 数据与升级

- 0.5.0 由服务端管理公开目录、图片、价格、规则和用户资料。临时筛选、令牌与图片缓存只留在客户端进程内。没有内置教学菜单、离线业务库、手动同步或整包恢复入口。
- [迁移基线](docs/050/S1.md)包括校内 325 条、周边 220 条历史资料，初始当餐核实数为 0。90 张同款参考照片关联 116 条供给。7 条旧示意绑定隔离，422 条缺图。目录不能证明实际营业、库存或配送范围。涉及忌口请向窗口再次确认配料。应用未接入支付或下单。
- **从 0.4.0 升级前**，请先核对[旧云端资料迁移](docs/050/private-migration.md)和[设备清理说明](docs/050/S3.md)。未上传的旧资料不会自动迁入账号。确认放弃并清理后，新版无法恢复这些内容。

## 开发与复测

[独立复验说明](docs/050/review.md)介绍干净检出、环境准备和运行入口。[25 项验收清单](tools/contract.json)覆盖基线复现、云端迁移、服务、Android 交互和候选包检查。完整验证需要包含 0.4.0 提交的 Git 历史、原基线签名条件、Android SDK 和两台专用测试模拟器。

在符合条件的干净检出根目录执行以下 PowerShell 命令。

~~~powershell
python tools/verify.py --all
python tools/gate.py build/acceptance (git rev-parse HEAD)
~~~

调试候选包通过证书校验和 ADB 反向转发访问隔离服务。单独安装 APK 可以打开身份入口，读取资料还需要匹配的服务。在已配置的 Windows 工作树运行 [RunDemo.cmd](RunDemo.cmd)，脚本启动临时 HTTPS 服务和新建的独立模拟器，退出后清理临时库。[RunServer.cmd](RunServer.cmd) 仅启动隔离 HTTPS 服务。若本机测试证书与交付包不匹配，演示脚本会重新构建调试包，需核对终端显示的 SHA-256。请勿用个人设备或正式数据库运行验收。

## 课程与版本档案

[课程材料总目录](docs/README.md) · [四份报告及填写清单](docs/course/填写与提交清单.md) · [24 条原始用户故事](docs/course/用户故事与验收.md) · [首轮](docs/首轮迭代.md) · [第二轮](docs/第二轮迭代.md) · [第三轮及 0.4.0](docs/第三轮迭代.md)

旧报告、界面图、测试数量及本机模式说明保留其原版本背景。0.5.0 的界面、流程和旧问题复测见[本轮对照](docs/050/S4.md)。真实试点、个人信息、成员分工及教师意见须另外据实填写。
