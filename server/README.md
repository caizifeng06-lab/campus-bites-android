# 食间后端与 Android 联调 · 0.5.0

<!-- CampusBites:delivery -->
> [0.6.0 开发记录](../docs/delivery/README.md) · D22 P1 整体验证与跨端改价 · P0 已记录 2 轮 · P1 已记录 0 轮 · P2 已记录 0 轮 · P1 整体验证通过（单列）。下文 0.5.0 部分保留为历史基线。
<!-- /CampusBites:delivery -->

[服务契约及 JSON 示例](../docs/050/contract-v2.md) · [公开目录](../docs/050/S1.md) · [账号与审核](../docs/050/S2.md) · [独立复验](../docs/050/review.md) · [版本交接](../docs/050/handoff.md)

本目录提供 Python WSGI 应用和 SQLite 数据层。请使用完整的本版服务模块。启动只建表，菜单、授权图片和可变配置由迁移工具写入。运行时无需 Android 工程和历史 Git 对象。将新代码复制到开发区不会更新公网服务。

## 选择运行方式

| 目标 | 入口 | 范围 |
| --- | --- | --- |
| 体验 Android 端 | 仓库根目录 [RunDemo.cmd](../RunDemo.cmd) | 独立模拟器及临时 HTTPS 服务，使用隔离数据 |
| 复查客户端与服务端行为 | 根目录 `python tools/verify.py --all` | 干净检出、受控测试身份、两个专用模拟器、证据目录 |
| 单独调试接口 | 下方 PowerShell 示例 | 单机 HTTP 回环服务。调试 APK 只连接隔离 HTTPS |
| 评估生产兼容性 | [已有只读记录](../docs/050/public-status.json) | 当次公开访问的观察。部署、权限配置和数据切换由管理员另行安排 |

仅需临时 HTTPS 接口时运行 [RunServer.cmd](../RunServer.cmd)。终端显示随机服务端口和本机证书路径，按 Enter 后移除临时数据库。

### 独立调试一份公开目录

使用含 SQLite 与 `hashlib.scrypt` 的 Python 环境。复测基准为 Python 3.13。[依赖比较](../docs/050/components.md)说明保留标准库实现的依据。首次导入需要包含 `1beef19` 的 Git 历史。以下命令在仓库根目录执行，始终显式指定新建的隔离库。省略 `--db` 会沿用旧默认目录。

~~~powershell
$lab = Join-Path $env:TEMP ("cb-api-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $lab | Out-Null
$db = Join-Path $lab 'isolated.sqlite'
python tools/migrate.py --db $db --out "$lab/preview" --preview
python tools/migrate.py --db $db --out "$lab/import"
python server/server.py --db $db serve
~~~

先检查预览，再执行导入。另开终端读取服务状态和前 3 条目录记录。结束调试时按 Ctrl+C 停止开发服务器。

~~~powershell
$base = 'http://127.0.0.1:8765'
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/v2/bootstrap"
Invoke-RestMethod "$base/v1/menus?limit=3"
~~~

只监听回环地址。健康检查的 `status` 表示进程连通，`initialized` 表示目录是否初始化。只迁入历史资料时没有可确认的当餐供应。验收工具另在临时库创建已核实的合成供给，供算法和交互复验。

### 建立隔离维护者

在同一个 PowerShell 会话沿用上面的临时 `$db`。第一条命令创建新维护者，终端会要求输入两次独立测试口令。第二条仅在需要额外管理范围时运行。

~~~powershell
python server/server.py --db $db create-maintainer curator --campus 粤海
python server/server.py --db $db grant-campus curator --campus 丽湖
~~~

客户端注册固定为学生，已存在学生不能通过上述命令直接提权。维护者只能审核已授权校区内他人的申请，不能读取其他用户的个人账本。公开目录和申请队列分开查询。学生可查看自己的纠错进度。

## 路由速查

路径均相对服务根地址。写请求为 UTF-8 JSON，使用 `Content-Type: application/json`。登录后以 `Authorization: Bearer <token>` 携带会话。凭证、令牌、私人响应与数据库均不得写入 Git。

| 方法及路径 | 身份与用途 |
| --- | --- |
| GET /health、/v2/bootstrap | 公开。初始化返回校区、地点、业务日、餐次、档位、规则和版本 |
| GET /v1/menus、/v1/catalog | 公开。前者分页读参考目录，后者要求 campus、day、period |
| GET /v2/offers/{id}、/v2/compare | 公开。限定相同校区、日期及餐次。比较再传 left 与 right |
| GET /v2/media/{id}/{revision}/{sha256} | 公开且有授权的当前图片，撤回或换图后旧 URL 失效 |
| POST /v1/register、/v1/login、/v1/logout | 注册和登录接收 user、password。退出携带令牌与空对象 |
| POST /v2/selection | 公开试选。登录后加入档案与历史条件。confirm 再核对供给 |
| POST /v2/preview | [本人反馈试算与同餐对照](feedback-preview.md)，不写就餐记录 |
| GET /v2/me | 本人身份、权限、资料及当前版本 |
| GET 或 POST /v2/me/{resource} | 本人的 profile、marks、meals、feedback、history。另有 GET report、POST undo |
| GET /v2/me/requests/{requestId} | 本人核对超时请求的回执 |
| POST 或 GET /v1/changes、GET /v1/changes/{id} | 登录后提交申请或查询有权查看的记录 |
| POST /v1/changes/{id}/review | 校区维护者采纳或拒绝，事务内重新校验权限和修订 |

- 菜单 `offset` 从 0 开始，`limit` 默认 30，范围 1–100。后续页携带首屏 `version`。读取时核对目录、媒体与配置版本。公开 JSON 支持 gzip。以 `priceCents` 表示分，null 表示缺价。预算输入单位为元。
- 账号为 3–24 位小写字母、数字或下划线，口令为 8–128 个字符且不能全为空白。会话期 8 小时。服务端保存独立盐、口令派生值及会话摘要。移动端只在进程中持有令牌。离线退出即清除客户端身份，服务端未收到退出时会话仍受有效期约束。
- [个人账本](../docs/050/ledger.md)以 UID 划分。本人分项写入提交 `base`、`requestId` 和 `data`。相同请求重放只确认结果。修改内容须用新请求号。版本冲突应读取新状态并重新确认。删除、反馈撤回及撤销的范围分别核对。
- 常见异常包括 400 输入无效、401 凭证无效或过期、403 无权限、404 资源失效、409 重名或版本冲突、413 请求超过 2 MiB、415 类型不支持、429 请求过多和 503 服务未就绪。匿名接口的 401 应作为服务异常处理。分进程限流仍需管理员的共享网关配合。

## 迁移、回退与旧版资料

1. 管理员冻结旧写入，保留一致的受控副本及后续写入记录。按[公开迁移与回退](../docs/050/migration.md)核对供给、价格和稳定编号。按[图片](../docs/050/media.md)、[地点](../docs/050/venue.md)、[规则](../docs/050/policy.md)分别检查发布和撤回。
2. 按[私人迁移](../docs/050/private-migration.md)从旧云端快照预览、分项导入、复读、隔离异常并重跑。未处理或整包隔离账号访问受保护资料会收到 503 和 `migration_required`。原设备未上传数据不在迁移范围。
3. 失败事务先回滚。已有新版写入后须保留新账本、删除版本及回执，在隔离副本核对，再按当前版本逐项补偿。不能用旧数据库覆盖新资料。核实与纠错继续遵循审核和代次规则。
4. [0.4.0 联调原文](https://github.com/caizifeng06-lab/campus-bites-android/blob/1beef199e448b22560f57f55f451a0be9cc72ec7/server/README.md)、[旧目录说明](catalog.md)及[旧部署流程](deploy/README.md)供追溯。旧版使用整包 `GET/PUT/DELETE /v1/data/{user}`、设备副本和手动覆盖。新版对已登录本人返回 410，对跨账号路径拒绝访问。旧 `campusLocal` 选项及本机回退流程不适用于 0.5.0。

运行 `python -m unittest discover -s server -v` 可单独检查服务代码。跨端状态、屏幕操作和候选包内容另见[完整验收目录](../docs/050/README.md)。
