# 食间

本项目的原创内容采用 [MIT + NO CLAUDE 许可（MITNC-1.0）](LICENSE)。第 2 条列明的 Anthropic 及其他排除对象不获授权。其他使用者可依照许可条款使用、修改、分发和商用。

第三方代码、依赖、[图片](docs/图片来源.md)、[校内数据](docs/校内数据.md)和[周边资料](docs/周边数据.md)各自适用原有条款。

**[项目文档总目录](docs/README.md)** · [四份课程报告与填写清单](docs/course/填写与提交清单.md) · [24 条故事与 96 项验收条件](docs/course/用户故事与验收.md) · [答辩演示](docs/course/答辩与演示.md)

面向深圳大学粤海、丽湖两校区的 Android 选餐应用。当前版本 **0.4.0**，可离线浏览、设置口味、按条件换菜、比较餐品及记录就餐。学生可以直接使用游客模式，账号和手动备份是可选功能。

![食间四个页面的 Android UI 本地渲染](docs/previews/v04/overview.png)

[两轮报告 PDF](docs/course/食间-第二轮及第三轮迭代报告.pdf) · [可编辑 Word](docs/course/食间-第二轮及第三轮迭代报告.docx) · [首轮迭代验收](docs/首轮迭代.md) · [视觉设计参考](docs/design/iteration-1.png) · [试用计划](docs/首轮试用.md) · [本地服务说明](server/README.md)

## 第三轮更新

「记录 → 口味报表」可按日期、菜品、类别及反馈原因回查原始记录。「我的 → 账号与同步」支持首次注册、登录、查看待备份状态和恢复预览。切换餐次时沿用预算和临时忌口，重置前可选择是否保留临时忌口。

[当餐目录与审核接口](server/catalog.md)已在隔离环境测试。管理员发布前，公网使用原有账号、备份及公开菜单。模拟器可在独立开发服务体验「我的 → 维护小组 → 校园维护」和「选餐 → 读取云端当餐菜单」。[查看本轮验收结果](docs/第三轮迭代.md)。

## 第一次使用

1. 在已配置的 Windows 电脑上，首次使用前手动重启，使 Windows Hypervisor Platform 生效。双击 [RunDemo.cmd](RunDemo.cmd)，它会检查硬件加速、构建调试包，启动 Campus_API_35 并安装应用。也可直接在兼容 Android 8.0 以上设备上安装调试 APK。
2. 选餐页默认提供 7 道虚构教学样例。点「口味」，选择「只看清淡」和「花生」，使用 15 元预算。选择「卖完了，换一道」后应换成同窗口 14 元的香菇滑鸡饭。把预算降到 12 元后，试着撤销跳过。
3. 在「发现」搜索菜品、食堂或商家。切换全部校区可查阅 [325 条校内记录](docs/校内数据.md)和 [220 条周边资料](docs/周边数据.md)。打开一道菜，选「加入对比」，再进入另一道菜的详情选「查看对比」。只有经过所选目录的维护者核实且符合当前日期、餐次和个人条件的校内菜品，才会出现在「核实菜单」推荐中。
4. 点「就吃这个」只选定本餐。实际吃完再点「确认吃过」，可填写短评，预览后保存。试用「以后少油」，在「我的 → 反馈与偏好」可以单独撤回。
5. 当前分支默认连接[课程 HTTPS 服务](https://api.qianban.cloud/campus-bites/health)，在「我的 → 账号与同步」用独立测试密码注册。仅手动备份，使用虚构资料。原本地账号与云端账号互不相通。需要切回模拟器本地服务时，先运行 [RunServer.cmd](RunServer.cmd)，再用 `gradlew.bat -PcampusLocal=true installDebug` 安装本地调试版。详见[接口和联调说明](server/README.md)。

在「发现」点「刷新」可更新公开目录，断网时可用最近一次完整缓存。勾选「只看照片」可隐藏 AI 示意和缺图项。90 张[同款参考照片](docs/图片来源.md)来自开放图库，详情页可查看作者及许可。门店相册保留原链接。公开资料附原始出处，价格、营业和配送范围需当日核实。应用无法判断实际配料和交叉接触，请向餐厅确认。没有接入下单、支付或实时库存。

## 开发和复测

本机可通过开始菜单中的“食间项目 Android Studio”打开，或在 Android Studio 打开 D:\Android\CampusBites。它与桌面项目指向同一目录。SDK 在 D:\Android\Sdk，使用 JDK 21、SDK 35、Build Tools 35.0.0 和 Gradle Wrapper 8.11.1。其他设备需配置 JAVA_HOME 与 ANDROID_HOME 或使用 Studio 选择 SDK，首次构建需要下载依赖。

~~~powershell
.\gradlew.bat testDebugUnitTest assembleDebug lintDebug
python -m unittest discover -s server -v
python study/analyze.py --self-test
~~~

调试包在 app/build/outputs/apk/debug/app-debug.apk。单元测试报告在 app/build/reports/tests/testDebugUnitTest/index.html，静态检查报告在 app/build/reports/lint-results-debug.html。Robolectric 测试生成的预览在 app/build/previews，示例记录只用于测试。

## 项目资料

- [0.3.0 图片、联网目录与选餐修复](docs/第二轮迭代.md)记录本轮测试与剩余范围。

- [首轮迭代](docs/首轮迭代.md)列出 10 条 P0 故事、测试结果与未验证项。代码对应 8a51120。
- [产品与技术方案](docs/产品与技术方案.md)、[竞品证据](docs/竞品证据.md)和[课程验收计划](docs/课程验收与迭代.md)保留立项阶段的判断及规划。
- 课程原始模板、学生身份信息、真实订单、账号数据库、签名密钥及试用原始数据保留在版本库外。
