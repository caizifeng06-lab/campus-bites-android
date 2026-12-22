# 食间 0.5.0 开发与复核

> 主线已合入 2f1d1da，合入点 3c6778b。此目录保留 0.5.0 的原六阶段与 25 项工程检查。当前使用[独立复核](../next/05-原25项逐项复核.md)和[下一版分级验收](../next/执行规程.md)。

[项目首页](../../README.md) · [总单 #46](https://github.com/caizifeng06-lab/campus-bites-android/issues/46) · [版本交接与课程证据](handoff.md) · [独立复验](review.md) · [后端联调](../../server/README.md)

开发分支 `codex/campus-050` 从 [0.4.0](../第三轮迭代.md) 的 `1beef199e448b22560f57f55f451a0be9cc72ec7` 建立。本轮开发范围为联网 Android 客户端、云端服务、迁移及自动验收。原有本机副本、整包备份、离线回退和教学菜单只用于旧版对照。正式部署与真人试点单列。

## 六阶段与 25 项检查

下表是[冻结清单](../../tools/contract.json)的索引。每行中的大写编号对应 `build/acceptance/artifacts/<编号>/`。验收结果取同一候选提交的最终报告，阶段说明和开发复测记录不能替代该报告。

| 阶段 | 检查编号 | 复核入口与主要证据 |
| --- | --- | --- |
| S0 基线与失败用例 | BASE、DESIGN、RUNNER | [原测试映射](trace.csv)、[独立补测映射](audit-trace.csv)、[交互原型](design.html)、[冻结设计判据](design.md)、[验收器自测](../../tools/runner_checks.py) |
| S1 云端数据 | MIG、MEDIA、BOOT、CONSIST | [公开目录](S1.md)、[字段映射](old-to-new.csv)、[迁移与回退](migration.md)、[图片授权](media.md)、[地点管理](venue.md)、[动态配置](policy.md) |
| S2 服务端 | AUTH、PRIVATE、RACE、RANK、REVIEW | [账号与审核](S2.md)、[接口](contract-v2.md)、[旧云资料迁移](private-migration.md)、[个人账本](ledger.md)、[推荐与试算](ranking.md)、[依赖比较](components.md) |
| S3 应用换代 | UPGRADE、ENTRY、GUEST、NODISK | [Android 升级与身份](S3.md)。查看同签名覆盖、三入口、受限深链、进程终止及私有目录检查 |
| S4 真实交互 | PREF、SWAP、RECORD、EMPTY、UI | [四页设计与旧缺陷复测](S4.md)。查看实际应用截图、界面观测、HTTPS 请求轨迹、九组尺寸和字号 |
| S5 候选版 | PAIR、FAULT、SUITE、HANDOFF | [双端与故障复测](S5.md)、[交接索引](handoff.md)、[复验说明](review.md)。核对双客户端、故障恢复、构建签名、包内容与完整报告 |

### S0 基线如何读取

每次从 Git 导出固定旧提交，先运行旧测试、构建、lint、签名和统计自测，再加入独立复核用例。校内与周边 JSON 按 Git 的 LF 字节重建，避免 Windows 行尾转换改变包内容。旧 APK 的 SHA-256 应为 `bcb3fe6db31a4f48933d26626ed2043ddb70f95f90eb01ad22ec68c264d27489`。该值仅对应旧版。

[基线检查](../../tools/baseline.py)使用固定旧代码的回环服务提供六页输入，校验版本、总数和唯一编号。查看 BASE 下的 `build.json`、`results/`、`reproduced.json`、`screens/` 与 `trace-check.json`。原有 79 项 Android 和 15 项 Python 均应成功。新增 12 项补测中只接受 A1、A2、A3、B 这四个已知旧失败及其具体断言，另有 1 项小屏检查。

[逐项追踪](../../tools/trace.py)共 107 条，保留 12 条、迁移 73 条、替换 22 条。这是旧断言的处理方式。新版须在相应检查中另行取得结果。原型只验证交互状态，不能证明设备表现。

## 验收运行与恢复

已用环境包括 Windows、JDK 21、SDK 35、Build Tools 35.0.0、platform-tools、Emulator、cmdline-tools、API 35 default x86_64 镜像、Python 3.13、Node 24、Git 和 OpenSSL 3。需设置 ANDROID_HOME 与 JAVA_HOME，准备 Gradle 离线依赖、可写的 SDK 父目录及旧版基线签名条件。缺原调试签名时无法重建相同的基线摘要，请记录阻塞。密钥不能入库或进入报告。

以下命令按目的选用。完整操作见[干净检出及复验说明](review.md)。

| 用途 | 在仓库根目录运行的 PowerShell 命令 |
| --- | --- |
| 从基线开始，仅验证至指定阶段 | `python tools/verify.py --stage S0`，可替换为 S1 至 S5 |
| 在同一工作树继续未完成阶段 | `python tools/verify.py --resume` |
| 从干净检出全量运行 | `python tools/verify.py --all` |
| 仅检查本提交到 S4 为止的已有证据 | `python tools/gate.py build/acceptance (git rev-parse HEAD) S4` |
| 核对本提交的全部清单和文件摘要 | `python tools/gate.py build/acceptance (git rev-parse HEAD)` |

[运行器](../../tools/verify.py)会核对提交、源码、阶段清单及附件摘要。指定阶段强制重跑目标阶段，前置证据不完整时从首个无效阶段开始。全量执行先将旧结果移入 `build/acceptance-archive/`。状态 RUNNING、FAIL、BLOCKED 均不能标记通过。先看 `progress.json` 的失败项及对应 `command.log`。已识别的环境阻塞退出码为 75，其他失败同样停止。修复后使用恢复命令。

## 交付目录

清单和安装包由运行器在 `build/acceptance/` 下生成，使用与报告配套的证据目录，仓库源码不附带这些生成物。

- `progress.json`、`attempts.json`、`history/` 记录进度、尝试次数与中断。只看最后一个检查的状态无法得出整轮结论。
- `S0.json` 至 `S5.json` 记录阶段提交、命令、退出状态、预期、实际观察及附件摘要。每项另有 `artifacts/<编号>/result.json` 和 `command.log`。
- `artifacts/HANDOFF/report.md` 和 `artifacts/HANDOFF/index.html` 为最终报告和证据导航。Android 场景的截图与 `details.json`、`http.json` 在相应检查目录。
- `artifacts/candidate.apk` 为待核对的隔离调试候选包。使用 S5.json 中的摘要核对实际文件，再检查 SUITE 的签名和安装包扫描结果。独立审查还需用交接任务包中的原始 gate.py 复查，仓库附有[对应脚本](../../tools/gate.py)。预检只检查结构、摘要和已知资源，不能替代业务复验。
