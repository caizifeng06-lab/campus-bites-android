# 食间生产交付单

交付日期为 2026-12-23 北京时间。基于 [#62 合并提交 ce5d1d4](https://github.com/caizifeng06-lab/campus-bites-android/commit/ce5d1d4b20b2d1d788fe784b069944df1a1277f4)，交付分支 `codex/console-ai-handoff`。跟踪 [#42](https://github.com/caizifeng06-lab/campus-bites-android/issues/42)、[#58](https://github.com/caizifeng06-lab/campus-bites-android/issues/58)。本文取代旧交接单中的静态站和独立演示站说明。

## 使用入口

| 入口 | 作用 | 复核结果 |
| --- | --- | --- |
| [正式控制台](https://campus-admin.qianban.cloud/) | 页面标注“正式环境”，网页和手机共用同一业务进程、数据库和版本 | 首页 200，CSP 仅同源连接，匿名 session 401、bootstrap 200 |
| [Android 初始化](https://api.qianban.cloud/campus-bites/v2/bootstrap) | 手机启动、目录、配置与媒体 | 匿名 200、schema_version 2，个人与管理资源匿名 401 |
| [生产操作说明](../../server/deploy/production/README.md) | CZF 发布、查看日志、备份、迁移和回退 | 只对本项目授权，维护操作会同时影响网页和 Android |

**仅一个正式管理员**，可在粤海、丽湖间切换。登录文件经本机私有目录交付，第一行账号、第二行口令、第三行网址。不要转发文件、截图或把口令写入工单。原演示账号未迁入。CZF 是 SSH 账号，不能拿 SSH 密钥登录网页。

1. 进入工作台，选择校区和餐次，在菜品管理查看图片、窗口、价格和核实状态。正式库迁移的是参考目录。抽查午餐粤海 270 条、丽湖 55 条均为待核实。现场核价和当餐供应确认仍待完成，禁止把演示数据当真实供给。
2. 在纠错审核中打开学生申请，核对原数据、当前值、申请值和凭证，填写理由并确认。复核时核对目录版本、手机刷新和操作日志。已记餐历史价格仍取消费时快照。需要恢复时走反向申请，避免覆盖后续更改。
3. 单管理员可以审核他人提交的合规申请。需要异人复核的本人申请会等待，不能自己批准。当前没有第二个账号来完成这类审核，未放宽规则。
4. 在运营配置查看选餐助手并刷新。仅授权员可以看到当前服务进程自启动以来的用量，重启重新计数。默认关闭，未配置模型密钥。学生 AI 接口只在手机端开放，网页不转发模型请求。
5. 操作完成后从账号菜单退出。异常先看服务状态及脱敏日志，勿为恢复演示画面重置账号、提交测试申请或回灌旧库。

## 环境和版本

- Android 核心服务使用 ce5d1d4，发布包 SHA-256 为 abb618d644627a7f61e199bd6a1aba05e464d945083ca6e7a5ef819310be0fc9。新生产入口采用 [runtime.py](../../server/deploy/production/runtime.py) 和 [gateway.py](../../console/gateway.py)。同进程处理 Android 请求与管理域名白名单路由。正式站不加载演示时钟、样例或默认口令。
- 静态站使用 build:live。首页 SHA-256 为 b13689c632e68e6950517f3c0c2bc41f1d417198c4b74208674061fdad9db8d0。管理员单独托管 [网页反代](../../server/deploy/production/live-console.conf)。静态版本、Nginx 和控制台网关由管理员维护。旧 console-site 与 console-api 命令只面向已退出公网的演示环境。
- [测试与差异记录](../reviews/console-62-release.md) 包含真实 APK 的隔离改价流程、失败样例和测试边界。公网只做管理员初始化、登录退出及读取验证，未写真实订单、改价、供给或审核记录。
- 原演示站 50173fc1 的 70 个账号和合成记录保存在原库，SQLite 一致性备份已核验。旧静态版本 r-b6b502e4215ea170c29ce1fc 与 r-83b09585632b94e546592664 已保留，演示进程停止且取消自启。切换前的反代配置另存于管理员备份目录。需要回退时先确认故障范围，禁止将演示库导入正式库。回到演示站要同时恢复独立进程、旧代理和演示静态资源并明确标记，不得混接正式接口。

## 复跑

在仓库根执行，输出目录使用仓库外新路径。两种构建分别用于隔离写入验收与正式站只读校验。

~~~powershell
$env:PW_CHANNEL='chrome'
Push-Location console
npm ci
npm test
npm run test:e2e
npm run build:connected
npm run build:live
Pop-Location
python -B -m unittest discover -s console -p "test_*.py"
python -B console/check_connected.py "$env:TEMP/cb-web-$([guid]::NewGuid())"
node console/tests/verify-site.mjs --live
~~~

下一步先核实真实供给。新增复核人、开通付费模型或生产写入验收均由负责人独立安排。多进程扩容前要把内存计数、限流和请求幂等改成共享存储。
