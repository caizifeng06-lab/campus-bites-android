# 0.5.0 独立复验手册

[交接与课程修订范围](handoff.md) · [迁移与回退](migration.md) · [旧云快照](private-migration.md) · [阶段索引](README.md)

## 先核验原件

从交付回执取完整提交号，与独立检出的 Git 提交比对。保留送审证据目录只读，打开 artifacts/HANDOFF/index.html 按阶段浏览观测、日志和截图。Markdown 版同目录 report.md。表中 BASE 对应旧提交的已知失败。应对照 PREF 和 SWAP 核实新应用表现。不可把旧版预期失败计入新版。下例在本机验收工作树根目录执行，复核包解压后可改用绝对路径。

~~~powershell
$env:PYTHONUTF8 = "1"
$env:ANDROID_HOME = "D:\Android\Sdk"
$env:JAVA_HOME = "C:\Program Files\Android\openjdk\jdk-21.0.8"
$env:Path = "$env:JAVA_HOME\bin;$env:ANDROID_HOME\platform-tools;$env:ANDROID_HOME\emulator;$env:Path"
$sha = git rev-parse HEAD
$ev = (Resolve-Path build\acceptance).Path
$apk = Join-Path $ev "artifacts\candidate.apk"
python tools\gate.py $ev $sha
python tools\gate.py --apk $apk
Get-FileHash -Algorithm SHA256 $apk
& "$env:ANDROID_HOME\build-tools\35.0.0\apksigner.bat" verify --verbose --print-certs $apk
~~~

核对 S5.json、SUITE/audit.json 及 11 个设备用例结果里的 APK 摘要和签名证书。只运行预检无法证明业务正确。对照源代码与未压缩的原始结果，检查异常分支、请求归属、截图、迁移账本和断言。全量复跑使用独立证书，跨检出生成的候选 APK 字节可能不同。旧版固定基线的哈希仍然必须完全相同。

## 启动验收应用

在原候选工作树运行下列命令。不要和验收器并行占用专用模拟器。Windows 资源管理器可直接双击 RunDemo.cmd。保持命令窗口运行，体验结束后回到窗口按回车。程序仅关闭本次创建的模拟器并清理临时数据库。

~~~powershell
.\RunDemo.cmd --check
.\RunDemo.cmd --smoke
.\RunDemo.cmd
~~~

- 第一个命令检查加速环境。第二个命令安装应用、实际走游客路径、确认选餐结果并保存 build/lab/launch-check/launch.png。第三个命令打开可交互模拟器。可先从游客进入发现，查看详情并尝试收藏。取消登录应回到原页面，再次点击后用本次启动输出的合成学生凭据登录。审核时使用另一个有权限的维护者身份，不可自审。
- 模拟器通过 ADB 反向端口映射访问本机隔离 HTTPS 服务。每次启动重新建库并固定测试时钟在 2026-12-21 午餐。历史资料和合成供应分别核对。学生和维护者口令随机产生，不使用真实身份。若只需后端可运行 RunServer.cmd，使用该窗口的临时地址和本次公开证书验证 HTTPS。
- 调试包仅信任配套实验端点，单独安装离开实验环境会无法连接。优先使用证书匹配的原候选 APK。实验叶证书有效期 30 天，本地密钥位于忽略目录，不随交付包传递。换机器、缺密钥或证书接近过期时，预览会构建新的实验包。对照启动输出的 SHA-256 区分预览重建与原件。正式配置单独审计，未部署和签发正式版。
- 禁止在保有未上传设备资料的主力机试覆盖。覆盖试验仅使用全新临时设备。取消应保存旧文件，二次确认放弃后无法从服务端找回未上传内容。

## 独立复跑

需完整 Git 历史、Windows、Python 3.13、Git、Node、OpenSSL、JDK 21、SDK 35、Build Tools 35.0.0、API 35 default x86_64 系统镜像、platform-tools、emulator、cmdline-tools/latest、可写的 SDK 父目录、Gradle 离线缓存以及原基线的调试签名环境。验收器拒绝外部项目环境变量、非隔离服务、已被占用的 5582 或 5584 设备。不得通过连接生产服务、复制报告或关闭断言消除环境阻塞。

~~~powershell
git cat-file -t 1beef199e448b22560f57f55f451a0be9cc72ec7
git worktree add --detach ..\CampusBites-independent $sha
Set-Location ..\CampusBites-independent
git status --porcelain
adb devices
python tools\verify.py --all
if ($LASTEXITCODE -ne 0) { throw "请检查 progress.json 与对应 command.log" }
python tools\gate.py build\acceptance $sha
~~~

中断后先保留 history 和失败记录，排除阻塞再在同一目录执行 python tools/verify.py --resume。它复验所有前置证据并从未完成的阶段重启。代码变动后重新冻结和全量执行。单项定位可用 python tools/verify.py --stage S4。隔离 Linux 开发区回归另见 [服务端说明](../../server/README.md)，需授权 SSH 凭据，不在默认离线命令中尝试连接。

### 复核顺序与记录

1. 先见证四条旧断言和 79 + 15 条原始测试。对照追踪表逐项查新实现，区分保留、迁移与替换。目录 545 行逐一核对，确认缺价、缺图、历史参考与当餐核实的区别。
2. 在两个临时客户端分别观察游客、学生与维护者。比较审核前后详情和排序、价格、标签、旧图撤回、停复业和动态预算。对比请求中的版本与屏幕内容，确认无须换包。关注新建账号、登录取消、待办复核和换号后的隔离。
3. 结合 PREF、SWAP、RECORD 的界面和请求逐步复现。按 UI/matrix.json 排查窄屏、大字号、输入法、系统栏、焦点和读屏描述。检查断流后回执、重复写入、删除后旧设备提交、过期登录与离线空态。
4. 给每个编号独立记录前置、操作、预期、观察、证据路径、结论与风险。证据不足写未验证。保持总单开启。不要填写现场试用、人员贡献或教师意见，独立复核不触发上线。
