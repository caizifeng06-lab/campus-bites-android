# 运行、复测与发布

## 本地运行

测试环境使用 Windows、Node 22.23、npm 12、Python 3.11 和 Chrome。项目根目录先确认 Git 包含媒体迁移所需的 0.4 历史提交。仅运行合成演示不需要 Python 或旧提交。

```powershell
Set-Location console
npm ci
npm run dev
```

访问 Vite 输出的本机地址，默认 `http://127.0.0.1:5173/`。按 Ctrl+C 结束。演示账户从右上角切换，刷新浏览器重置。要手工检查本机真实接口，两个终端都在 `console/` 下，分别运行 `python lab.py` 和 `npm run lab`。启动时在系统临时目录里创建独立 SQLite 文件，使用已有迁移函数和七道固定测试供给，业务时钟固定在 2026-12-21 午餐。使用原服务处理 HTTP，控制台不直接访问数据文件。

本机一次性账号为 review_a 和 review_b（粤海）、review_c（丽湖）、learner（学生，不能登录控制台）。测试口令均为 `local-demo-only`，勿用于其他环境。服务只监听本机 18765，不接受外部数据库路径。正常退出后清理临时目录。不要将 Vite 或临时服务暴露到公网。

## 自动化

先停手工 lab。使用 Git 完整克隆，浅克隆若缺对象可运行 `git fetch origin 1beef199e448b22560f57f55f451a0be9cc72ec7`。以下命令从 console 目录运行。无本机 Chrome 时可安装 Playwright 对应 Chromium 并省略 PW_CHANNEL。

```powershell
npm test
npm run build
$env:PW_CHANNEL='chrome'
$env:PYTHONUTF8='1'
npm run test:e2e
Set-Location ..
python -X utf8 tools/experience.py check
python -X utf8 tools/test_experience.py
```

Playwright 顺序使用 5190（纯演示）、5191（隔离接口）和 18765（Python），不复用已运行的服务。测试失败时保留本地输出，避免分享含令牌的网络记录。

|覆盖层|检查点|判据|
|---|---|---|
|[Vitest](../../console/tests/domain.test.ts)|金额、身份与范围、修订与原证据、过期及驳回、安全链接|5 例。无授权默认拒绝，最多两位小数，采纳保持供给 ID 与图片|
|[Playwright 演示](../../console/tests/console.spec.ts)|改价、刷新、消费快照、反向申请、并发、空理由、双人发布和回退、停用、缺图、失败、撤图、举报、错配、新窗口、新菜、售罄、空搜索|6 组。拒绝错误操作，历史和异人审批链可追踪|
|Playwright + 原 Python 服务|独立学生 API 建账、提交，网页维护者审核，学生按新版本重读，驳回、自审、越区、重放、并发、撤销会话、媒体读取、配置只读|1 组。10 元变 11 元，驳回后不变，另一申请先发布 14 元，迟到审核返回冲突，旧消费始终 1000 分。管理页面无个人账本请求|
|公网静态站|HTTP 跳转、证书主机名、首页与资源、浏览器审核路径、无联调入口|仅演示，不以静态页代替 API 或手机验收|

## 下一阶段验收

1. 安卓开发端提供同一候选 APK 和隔离 API 版本。用学生设备提交修改，在另一台电脑以维护者登录，检查同一申请 ID 和原价。重复点击、重发、断流、撤权、切换校区都要覆盖。
2. 采纳时记录前后 catalog_version、供给 ID、revision、服务端 day/period、priceCents、媒体版本。学生设备主动刷新后比对新价、历史、忌口和图片。驳回不增加版本，旧版本提交不得覆盖新价。
3. 在非公开测试环境覆盖图片大小与格式、去定位、授权撤回、同名异店、旧 URL 失效，配置预览与回退、空权限、最后管理员和并发授权。统计未采集时返回 null。禁止把账本和私人原文纳入审计。
4. 正式发布前独立验收服务端鉴权、审计、备份恢复及回滚，留存脱敏证据。学生真实体验、就餐热度、真实供给量和运营成本另行试点。

## 发布边界

宝塔新建的独立站点为 `campus-admin.qianban.cloud`。仅发布本地 `npm run build` 的 dist 文件。先核对压缩包 SHA-256 和文件清单，再上传带哈希的 JS/CSS、品牌图与参考图，最后原子替换首页。保留上版首页与依赖以备回滚。站点启用 HTTPS，演示阶段 CSP 禁止网络请求，`/_lab/` 拒绝访问。勿将测试脚本、源码、口令、工作目录或 Git 元数据放入站点。若将来切换正式接入，需独立设计经授权的 API 来源与会话策略并重新验收。
