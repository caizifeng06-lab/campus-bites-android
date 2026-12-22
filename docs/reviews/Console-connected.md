# 管理控制台同域接入与验收

2026-12-22 · 开发分支 codex/campus-student-delivery · 起点 aeef557

**公网仍为原型，联网版尚未切换。** [站点](https://campus-admin.qianban.cloud/) 只读复查仍直接显示工作台。站点管理权限可校验和替换静态文件，新增持久服务和反向代理需由管理员处理。原版未暂停，未修改正式数据库和日常设备。

- 关联任务：US31、#41、#42、#50、#56。用户要求原网址使用已实现的管理能力。
- 用户任务：维护者登录，核对学生纠错，审核后在目录读回新价格。切换到授权账号管理角色。退出后失去操作权限。
- 保留与风险：保留原管理布局、校区、角色权限和异人审核。必须区分静态展示、临时联调、联网构建和公网实际版本。接口失败时不切换身份或静态数据。
- 工程证据：console/tests/connected.mjs 的 browser.json 与 result.json 记录 13 个页面、两次登录退出与一次审核。console/test_gateway.py 和 console/test_connected_service.py 共 12 项，前端 8 项、原浏览器 16 项通过。Linux 隔离目录 verify_host.py 通过。站点静态校验通过。公网未就绪。
- 前后对照：before.png 中无密码框、9 个导航项目。联网候选 00-login.png 需登录，01-home.png 读取当前校区数据，维护者无账号权限项，授权员可见。
- 设计与实装：沿用原控制台框架，实际核对 Edge 1440×960 下 00-login.png、01-home.png、02-compare.png 和各管理页，不借此宣称公网生效。
- 图片与演示：06-dishes.png 和 10-media.png 实际解码同源媒体。周边历史条目仍与当餐供应区分。隔离服务保留图片授权、异人审核和撤回，缺图不补错图。
- 推荐与反馈：08-nearby.png 区分参考价格与当餐供给。12-config.png 为授权校区的配置。没有让后台查看私人消费或口味档案。
- 留存风险：正式切换前须配置同域代理并核对 CSP、限流、口令交接、权限与回退。浏览器测试只用一次性口令，原始证据与候选库不入仓。未建立正式移动端回源。
- 工程结论：通过
- 体验结论：已审阅
- 真人试点：未验证
- 正式上线：未验证

## 接入范围

| 页面 | 实际数据通道和复核 |
| --- | --- |
| 登录、退出、会话 | /console-api/v1/login、logout 和 v2/admin/session。令牌只在内存，错误、过期或无校区不进入管理态。 |
| 工作台、纠错审核 | summary、changes、单项详情和复核。待审的 12 元宫保鸡丁改为 13.50 元，目录版本加一，重启后读回不变。 |
| 窗口热度、食堂与窗口、目录层级 | 授权校区 summary、catalog、venues 与 venue-changes。热度只显示超过保护门槛的样本。 |
| 菜品管理、当餐供应、周边商家 | bootstrap、catalog、menus 与变更接口。周边不计入当餐供应。 |
| 图片管理、评价审核 | 同源媒体、media、media-changes、reviews/queue 和 review-reports。无待审评价时显示空态。 |
| 运营配置、操作日志、用户权限 | config、drafts、history、audit、users。维护者不显示用户授权，账号管理员可访问。 |

页面访问覆盖 13 项导航，不等同于每项写入均已在公网执行。实际联网包的页面测试采用临时回环地址，由测试适配器校验并映射本机同源 Origin。服务器 WSGI 独立复核使用该站点的固定 Origin，未以此替代实际站点重测。

## 当前阻塞和恢复顺序

1. 站点原首页 SHA-256 为 `c1243ebe940f542947cc3e3b8030fb028bcc8bd5c4b589765034fa38a6e1d791`。校验后恢复原工作 dist。公网仍为 `connect-src 'none'`，同源会话与初始化均返回 404 HTML。不能只替换首页。
2. 联网候选首页摘要 `6ca48b6a36a9a584a4dca591bf1f6c4047435b84ea63616041771e0f853ed0f1`，独立部署包摘要 `c5d9a2b75ce899c44f4af435c6ee55acb0e5a9eb8af1db5871c43efb4639d07a`。服务器静态校验为 6 个条目、808308 字节。数据库模板只供独立部署，不包含可用账号口令。
3. 管理员按 [服务交接](../../console/deploy/README.md) 配置独立进程与 [同源站点配置](../../console/deploy/site.conf)。不要改正式 Android 服务，也不要将演示库导入正式库。保留原路径前缀。CSP 需替换原策略，叠加新策略仍会被旧策略限制。
4. 执行 `node console/tests/verify-site.mjs --ready`。需首页允许同源连接，匿名会话 401 JSON、初始化 200 JSON。只有检查通过、获得发布授权后才可按交接说明切换。发布后不加 --ready 重测，核对首页摘要、登录控件，再以受控账号复验各角色。浏览器探针只读，无凭据。

## 隔离复测

在本机仓库根执行。需要 Node 及 console 锁文件依赖、Python 3.11+、本机浏览器和完整历史媒体。除最后的公网只读检查外，不依赖线上业务接口。

~~~powershell
$env:PYTHONUTF8 = "1"
$env:PW_CHANNEL = "msedge"
$proof = Join-Path $env:TEMP ("cb-admin-" + [guid]::NewGuid())
Push-Location console
pnpm test
pnpm run build:connected
Pop-Location
python -B -m unittest discover -s console -p "test_*.py" -v
python -B console/check_connected.py "$proof/browser"
python -B console/build_candidate.py "$proof/candidate"
node console/tests/verify-site.mjs --ready
~~~

每次重建会重新生成失效的随机验证值，压缩包摘要随之改变。验收和交接必须使用同一份包。
