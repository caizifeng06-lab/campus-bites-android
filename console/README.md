# 食间控制台 · 本机复核与联网候选

[公网接入进度与验收](../docs/reviews/Console-connected.md) · [管理员交接](deploy/README.md) · [站点配置](deploy/site.conf)。构建联网版使用 npm run build:connected，输出 dist-connected。原 npm run build 仍为静态原型。切换网页前须通过站点代理和 CSP 检查。

在仓库根目录执行 `console\RunConsole.cmd`，或在交互终端运行 `python -B console/lab.py --web`。用浏览器打开 [管理工作台](http://127.0.0.1:5191/)，从终端选择账号和一次性生成的口令。关闭网页后在终端按 Enter，销毁本次临时库。请勿录屏口令、填写个人信息或选择私人照片。

- 已安装 Node.js 和 Python 的新环境需要先在此目录执行 `npm ci`。本机运行的 Vite 网页占用 5191，隔离服务占用 18765。端口占用时先退出之前的演示。
- 若要同时看手机，在仓库根目录运行 `python -B tools/dual_demo.py`。使用项目 Android SDK、JDK、离线构建依赖及 API 35 镜像，临时模拟器仅使用 5584 和 5585 端口。两种入口任选一个。默认不启用远程模型。
- 在网页选粤海审核员，进入待处理的宫保鸡丁调价，查看原价、申请价、证据和当前值。填写理由后确认通过。两端刷新目录，价格应从 12 元变为 13.50 元。用操作日志追踪原申请，回退也需新申请和另一位维护者确认。
- 两个粤海账号可以交叉复核，丽湖账号用于核对校区隔离。账号授权需要单独使用终端标出的授权账号。学生账号仅用于手机。授权列表以账号编号检索，不显示私人订单、账本、忌口或会话。
- `npm run dev` 与 `npm run build` 保留独立静态原型。接入临时数据的入口使用 `vite --mode lab` 和本机白名单代理。网页服务异常时不会自动显示另一套数据。

## 复测

先关闭正在运行的演示。安装 Playwright Chromium 或在 PowerShell 中设置 `$env:PW_CHANNEL='msedge'` 使用已安装的 Edge。进入本目录，依次运行以下命令。

```powershell
npm run build
npm test
npm run test:e2e
python -B smoke.py (Join-Path $env:TEMP ("campus-web-" + [guid]::NewGuid()))
```

浏览器套件使用 5190、5191 和 18765，验证静态原型与有权限控制的固定数据。最后一项需要 OpenSSL，另建图文临时库，通过 HTTPS 查询、真实网页审核、HTTPS 再查询验证两条访问路径，保存工作台、价差、窗口热度和菜品目录截图。该项不启动 Android 设备。详见[本次复核](../docs/reviews/Audit-console.md)和[管理接口](../docs/delivery/P1-api.md)。
