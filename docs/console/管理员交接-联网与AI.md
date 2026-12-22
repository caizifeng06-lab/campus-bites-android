# 食间管理端交接单

从 [开发分支](https://github.com/caizifeng06-lab/campus-bites-android/tree/codex/campus-student-delivery) 取源码。交接包只含说明、配置示例与测试记录，不含部署凭据、数据库或候选程序。

交给网站与服务管理员。目标是让 https://campus-admin.qianban.cloud/ 的管理操作能被配套 Android 服务读回，且操作有权限和审计记录。公网仍在原静态版本。本次未发布、未改 Nginx、未写正式库。项目所有者已将控制台后续制作与上线交给管理员。

## 已完成

| 范围 | 可复用交付物 | 验证边界 |
| --- | --- | --- |
| 公网入口 | 原静态演示 9 项导航，当前版本 r-original | 这次只读复查首页 200，策略仍是 connect-src 'none'，下方两个接口均 404 HTML。静态演示刷新重置 |
| 联网前端 | 分支 codex/campus-student-delivery 的 console，原联网基线 dc01db2，构建方式 pnpm run build:connected | 已有登录、退出、按角色显示菜单，服务错误不转为静态数据。13 个页面已在隔离环境打开，未在公网逐操作验收 |
| 联网后端 | console/gateway.py、connected_service.py、hosted.py，server 下的业务模块 | 已隔离验证登录、权限拒绝、价格审核从 12 到 13.50 元、重启后读回及退出。CZF 编辑区通过静态 check，未执行 publish |
| 本次 AI 增量 | server/meal_assistant.py、admin_api.py、console/src/AdminConfig.vue | 全站授权员读取运营配置时可取得进程级 assistantUsage。新增只读用量展示，后端有权限测试。网页由管理员负责联调、构建和部署。原包不含该增量 |

13 项包括工作台、窗口热度、食堂与窗口、目录层级、菜品管理、当餐供应、周边商家、纠错审核、图片管理、评价审核、运营配置、操作日志、用户权限。相较旧静态版，窗口热度、目录层级、周边商家、评价审核需联网版。逐页 API 与原测试见 [联调记录](../reviews/Console-connected.md)。不能由页面可打开推断每项写操作已完成。

## 管理员需要完成

1. 确定数据边界。原包独立运行仅能管理其隔离演示库。若要与手机共用，必须让管理网关和 Android API 指向同一套获批的隔离业务服务和数据源，并分别限制管理路由与学生路由。当前手机演示使用电脑回环地址和临时证书，不会自动同步公网。禁止把手机调试地址或开发代理暴露在公网，不导入正式库。
2. 选择版本。可先用下方冻结包验证独立管理能力。需要 AI 用量请取本次分支源码重建前后端，按 [联网构建说明](../reviews/Console-connected.md) 运行测试、build:connected、build_candidate.py 和 verify_host.py，重新记录整包、首页摘要。不要将新旧包混用。生产密钥不放入压缩包、前端、仓库、控制台配置表或日志。
3. 按 [部署步骤](../../console/deploy/README.md) 在静态站点根目录外校验、初始化独立状态、以低权限服务账号托管 WSGI，监听 127.0.0.1:18835。一次性初始化生成的账号通过私有渠道移交。落实账号停用、轮换、审计保留、备份与恢复。CZF 可操作静态资源，无法替代这一服务配置。
4. 在该域名按 [配置样例](../../console/deploy/site.conf) 保留 /console-api/ 完整前缀，正确转发 Origin 与 Authorization，替换 CSP 的 connect-src 'none' 为 'self'。配置入口限流、访问控制、日志脱敏，禁用开发代理与 API 静态回退。仅站点管理员执行配置验证和重载。
5. 在仓库根执行 node console/tests/verify-site.mjs --ready。未登录 /console-api/v2/admin/session 必须返回 401 JSON，/console-api/v2/bootstrap?campus=粤海 返回 200 JSON 且 schema_version 为 2。确认 connectSelf 和 ready 为 true 后，再备份编辑区 dist，将同一版 site 内容完整替换进去，依次执行 console-site check 和 publish。当前 dist 曾恢复为旧版，不可直接发布。
6. 执行 node console/tests/verify-site.mjs，核对 online 和首页摘要。分别用维护者、复核者、账号授权员验证 13 项导航、跨校区拒绝、撤权、刷新和退出。用一条合成改价记录跑手机提交、异人审核、手机刷新、历史价格不变、撤回及日志。另测图片撤回、售罄、评价举报、配置恢复及服务中断。记录未完成写操作并继续补齐。
7. 若失败，核对 console-site status 上一版本，再执行 console-site rollback；恢复旧代理和 CSP，停止新增服务，保留隔离状态供核查。请回传上线版本、首页摘要、接口状态、跨端证据和未完成项，不回传凭据。

## AI 对接注意

学生在手机端主动确认后调用 POST /v2/ai/tools 直接查菜和准备操作，或 POST /v2/ai/meal 辅助理解。参阅 [AI 接口与限制](../next/DeepSeek选餐工具.md)。控制台只看 GET /v2/admin/config 的 assistantUsage，不应把学生 AI 路由加到管理网关。普通维护者不返回用量字段。现有进程指标仅能观察同一进程内的模型调用，单独部署的网页服务不会读到另一台电脑的额度。若拆进程或多副本，需补共享限流、幂等存储、统一计量、密钥托管与开关，再启用公网模型。前端需核对关闭、剩余、耗尽、冷却和刷新，不能展示提示原文、账号、密钥或订单。模型失败也可能计费，服务商账单为准。

## 冻结包定位

- CZF 隔离区 /work/admin-console/connected-6ca48b6a/connected-01.tar.gz，展开目录为同级 bundle。宿主机不能直接访问时通过私有渠道获取同名包。
- 包 SHA-256 为 c5d9a2b75ce899c44f4af435c6ee55acb0e5a9eb8af1db5871c43efb4639d07a。
- 候选首页 SHA-256 为 6ca48b6a36a9a584a4dca591bf1f6c4047435b84ea63616041771e0f853ed0f1。
- 原公网首页 SHA-256 为 c1243ebe940f542947cc3e3b8030fb028bcc8bd5c4b589765034fa38a6e1d791。
- 只可将 site 目录作为公开资源。完整包留在私有目录。当前跟踪单为 [#42](https://github.com/caizifeng06-lab/campus-bites-android/issues/42)。
