# 食间 0.5.0 开发与复核

执行范围以 [#46](https://github.com/caizifeng06-lab/campus-bites-android/issues/46) 为准。分支 `codex/campus-050` 从 `1beef199e448b22560f57f55f451a0be9cc72ec7` 建立。0.4.0 的本机副本、手动备份和教学菜单只用于升级对照，不再是验收目标。旧版记录见[第三轮迭代](../第三轮迭代.md)。

## S0 复核入口

- [追踪 79 项 Android 和 15 项后端测试](trace.csv)，[追踪独立补测 12+1 项](audit-trace.csv)。目标编号用于追踪，新版通过需要另有实际结果。
- [交互原型](design.html) 与 [冻结的交互、权限和布局判据](design.md)。原型测试只验证页面状态变换。
- [固定的 25 项检查](../../tools/contract.json) 与 [只读证据预检](../../tools/gate.py)。验收运行器在 [verify.py](../../tools/verify.py)，按编号调用实际脚本。未实现的测试命令退出非零。

### 运行环境

Windows，JDK 21，已配置 ANDROID_HOME、JAVA_HOME，SDK 35、Build Tools 35.0.0、platform-tools、Emulator、cmdline-tools latest、android-35 default x86_64 镜像，已缓存 Gradle 离线依赖，原机调试签名，Python 3.13、Node 24、Git 与 OpenSSL 3。Android SDK 的父目录需能写临时目录。工具不使用任何线上库或外部账号。不能公开签名密钥。其他机器缺少旧调试密钥时无法复现完全相同的旧包摘要，应明确记录阻塞。

```powershell
python tools/verify.py --stage S0
python tools/verify.py --resume
python tools/verify.py --all
python tools/gate.py build/acceptance (git rev-parse HEAD) S0
```

指定阶段会复查前置证据，目标阶段强制重跑。恢复会检查提交、源码、结果和附件摘要，取首个未完成的阶段，按完整依赖顺序继续。全量运行需要干净检出，旧证据移至 build/acceptance-archive，现行证据在 build/acceptance。progress.json 记录当前操作，history 保存尝试，S0.json 至 S5.json 分阶段出具。状态 RUNNING 无通过效力。失败返回非零，缺少环境时返回 75，先查对应 artifacts 下的 command.log。修复后用 --resume 继续。独立复核时再用任务包原 gate.py 核对同一提交。预检通过不能代替行为测试。

### 基线如何复现

每次从 Git 导出固定提交到新目录，先跑原测试、构建、lint、签名和统计，再注入原始独立测试。校内与周边 JSON 用 Git 中的 LF 字节重建，Windows 自动转为 CRLF 会令安装包摘要改变。旧版 APK 的 SHA-256 必须为 `bcb3fe6db31a4f48933d26626ed2043ddb70f95f90eb01ad22ec68c264d27489`。独立补测的六页输入来自固定旧代码的回环服务，校验版本、总量与唯一编号，不向公网提交请求。

| 问题 | 操作 | 旧行为与修复判据 |
| --- | --- | --- |
| A1 · #6 | 12 元、清淡、避花生，只保存喜好家常 | 回到 15 元且清淡关闭。新版保留显式本餐条件 |
| A2 · #6 | 接上一步撤销档案 | 又丢失临时花生限制。新版只撤销本次字段 |
| A3 · #6 | 没有手调预算时将常用值设为 18 | 档案 18、首页 15。新版跟随 18，显式覆盖仍保留 |
| B · #3 | 默认 15 元换批，03 号香菇滑鸡饭售罄 | 只剩 06 号黑椒牛柳饭。新版恢复未明确跳过的 03 号番茄滑蛋饭 |

旧版只接受这四个失败及对应断言位置、异常和实际输出，其他原测试与补测均需通过。复现原始证据位于 artifacts/BASE 下的 reproduced.json、results、screens、build.json 和 trace-check.json。新版在 PREF、SWAP 重新验证，不能复用旧测试的失败结论。
