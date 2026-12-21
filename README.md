# 食间

单校食堂选餐 Android 项目。当前版本 0.1.0 用七道虚构菜演示“首选卖完了，还能在原窗口吃什么”。界面支持预算、清淡、花生避忌、切换候选、本餐跳过、逐项撤销和重置。无需登录和联网。没有接入真实餐厅或库存。

## 从这里开始

- [产品与技术方案](docs/产品与技术方案.md) 说明五项功能增量、技术选型、数据模型、拟定接口和 AI 试验方法。
- [竞品证据](docs/竞品证据.md) 列出六个案例、深大公开菜单线索和对照试用办法。
- [课程验收与迭代](docs/课程验收与迭代.md) 对应五个评分部分，含用户故事、测试用例、控制流图和独立路径。

## 在已配置的 Windows 电脑上运行

1. 首次使用前重启 Windows，使已启用的 Windows Hypervisor Platform 生效。
2. 双击根目录的 [RunDemo.cmd](RunDemo.cmd)。它检查硬件加速、构建调试包、启动 Campus_API_35 模拟器并向该设备安装和启动应用。首次启动请等系统桌面加载。若已从 Studio 启动了同一设备，直接在 Studio 中运行即可。
3. 修改程序时从开始菜单打开“食间项目 Android Studio”，或在 Android Studio 选 Open 打开 D:\Android\CampusBites。它指向桌面项目的同一份文件。SDK 目录为 D:\Android\Sdk，Gradle 使用 JDK 21。
4. 选 15 元，打开清淡和避开花生，点击“卖完了”。应从番茄滑蛋饭切到香菇滑鸡饭。降为 12 元后应无符合条件的菜，撤销后应恢复 10 元的番茄滑蛋饭。

其他电脑需安装 JDK 21、Android SDK 35 和 Build Tools 35.0.0，配置 JAVA_HOME 与 ANDROID_HOME 或通过 Android Studio 配置 SDK。可用任意 API 26 及以上的兼容测试设备从 Studio 运行。脚本默认寻找指定名称的模拟器。仓库不包含机器路径配置文件、签名密钥、订单或课件。

## 构建与测试

在项目根目录运行以下命令。Gradle Wrapper 固定为 8.11.1，首次构建需下载依赖。

~~~powershell
.\gradlew.bat testDebugUnitTest assembleDebug lintDebug
~~~

调试包在 app/build/outputs/apk/debug/app-debug.apk。测试报告在 app/build/reports/tests/testDebugUnitTest/index.html。2026 年 12 月 21 日已从桌面目录完成构建和 22 项 JVM 单元测试，调试签名验证通过。联网静态检查 0 错误，两条依赖升级提示。重启前硬件加速尚未生效，软件模拟未完成启动，设备交互和启动脚本的安装阶段仍待实测。

## 后续协作

主分支 main 保留可复测版本。建议按故事开分支，如 feature/US04-preference-preview。提交说明写明需求编号和行为变化，合并前附测试结果、可复现步骤和界面变更截图。原调研及课程模板保留在仓库外。不得提交真实订单截图、访问令牌或学生身份材料。

下一轮先核实菜单来源和餐次有效期，完善空结果提示与个人反馈预览。档案持久化、登录、后台审核、多人合餐、截图识别和模型均属于后续工作。
