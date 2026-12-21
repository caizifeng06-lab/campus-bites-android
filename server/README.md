# 食间后端与 Android 联调

[开发账号、服务配置和发布流程](deploy/README.md)

## 版本兼容

0.4.0 增加[按餐次核实的目录和审核接口](catalog.md)。开发环境与公网版本独立，发布时请按[升级与回退步骤](deploy/README.md)一起部署 server.py 和 catalog_store.py。应用在旧服务上仍可使用下表接口。若读取新目录失败，可继续查看公开资料或选择本机维护。

| 0.4.0 新接口 | 身份 | 作用 |
| --- | --- | --- |
| GET /v1/catalog | 公开 | 按校区、深圳日期和餐次取一份完整快照 |
| POST /v1/changes | 已登录 | 提交新增、纠错、调价、停复业等申请 |
| GET /v1/changes 或 /v1/changes/{id} | 已登录 | 申请人查自己的记录，维护者查授权校区 |
| POST /v1/changes/{id}/review | 校区维护者 | 采纳或驳回他人的申请并留下审核依据 |

公开目录可协商 gzip。客户端只在解析及校验通过后使用整份菜单。私人备份、登录响应和申请详情不经过此压缩逻辑。

## HTTPS 课程环境

默认基址为 `https://api.qianban.cloud/campus-bites`。Android 在「我的 → 账号与同步」中使用下表的账号与备份接口。游客数据保留在设备上。价格和供应信息仍需核实，自 Android 0.3.0 起，首次启动使用内置菜单，在「发现 → 刷新」手动请求完整公开目录。分页校验成功后保存本机缓存，断网或跨页版本变化保留旧目录。目录查询不附带账号或个人记录。

| 方法 | 路径 | 输入 | 成功响应 |
| --- | --- | --- | --- |
| GET | [/health](https://api.qianban.cloud/campus-bites/health) | 无 | `{"status":"ok"}` |
| GET | [/v1/menus](https://api.qianban.cloud/campus-bites/v1/menus?limit=3) | 可选 kind、campus、place、q、offset、limit | version、total、offset、limit、items |
| POST | /v1/register | user、password | user、uid、role、token、expires、revision、hasData |
| POST | /v1/login | user、password | 同注册。expires 为 Unix 秒 |
| POST | /v1/logout | Bearer 和空对象 | `{"ok":true}` |
| GET | /v1/data/{user} | Bearer | revision、data。未备份或已删除时 data 为 null |
| PUT | /v1/data/{user} | Bearer、base、requestId、data | revision、replay |
| DELETE | /v1/data/{user} | Bearer、base、requestId | revision、replay |

所有写请求使用 `Content-Type: application/json`。需要登录时发送 `Authorization: Bearer <token>`。注册只创建学生，角色由服务器决定。错误响应含 error 字段，代理层返回的错误可能没有 JSON。400 表示请求无效，401 表示凭据无效或会话已过期，403 表示越权，409 表示重名或版本冲突，413 表示超出 2 MiB，415 表示格式不支持，429 表示应稍后重试，503 表示服务暂时不可用。

菜单可按校区（粤海、丽湖）、类型（校内、周边）和场所全名筛选。q 匹配菜名、地点、窗口或类别。offset 从 0 开始，limit 默认 30，范围 1–100。version 标识整份目录。id 与 Android 的 decodeMenu 对齐。数据来自 app/src/main/assets，记录的 date 为来源日期，status 固定为待核实，price 单位为元，null 表示待核价。

~~~powershell
$base = "https://api.qianban.cloud/campus-bites"
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/v1/menus?campus=粤海&kind=校内&q=牛肉&limit=3"
~~~

首次 PUT 请求示例，data 是包含 JSON 对象的字符串。真实备份以 Android 导出内容为准。请求编号使用 16–64 个字母、数字、下划线或短横线。网络中断后原样重试，变更内容时换新编号。

~~~json
{"base":0,"requestId":"class_demo_00001","data":"{\"version\":1}"}
~~~

## 模拟器与本地服务

Python 3.11 及以上，需包含 SQLite 和 hashlib.scrypt。开发服务使用标准库，仅读取仓库中的两份菜单文件并监听 127.0.0.1。模拟器使用 10.0.2.2 访问宿主机。在项目根目录运行 `gradlew.bat -PcampusLocal=true installDebug`，省略该参数则连接 HTTPS。两套账号库相互独立，切换环境请另取账号名，避免同名身份冲突。

## 启动

在项目根目录打开 PowerShell，执行以下命令并保持窗口运行。按 Ctrl+C 停止服务。

```powershell
python server/server.py serve
```

另开终端检查连接，返回 `status = ok` 即表示服务已启动。

```powershell
Invoke-RestMethod http://127.0.0.1:8765/health
```

账号和备份默认保存在当前 Windows 用户的 `%LOCALAPPDATA%\CampusBites\sync.sqlite3`，不写入 Git。若需要独立测试库，所有命令都应在子命令前带同一个 `--db` 路径。从 0.4.0 起，设备按服务地址和 UID 隔离副本。同一地址的同名账号若换了 UID，客户端会拦截登录以保护原副本。

## 注册与维护者

- 在应用“账号与同步”中用 3–24 位小写字母、数字或下划线注册。口令 8–128 位。注册后自动登录学生账号。无需姓名、手机号或邮件。游客记录与各账号分开保存。
- 以下命令只在当前数据库创建目录维护者，不能改变云端权限。按提示两次输入新的测试口令。已注册的学生名不能直接提升权限。

```powershell
python server/server.py create-maintainer curator --campus 粤海
```

维护者没有访问他人备份的权限。公开菜单接口只读。本机维护只影响当前设备。校园维护由新后端按校区授权，原维护者升级后须显式获授辖区。

## 验收演示

1. 游客先收藏一道菜，注册账号 A。确认 A 看不到游客的收藏。打开“备份到账号”，查看确认范围后取消，确认没有上传。
2. 在 A 中记录用餐，手动备份。确认后，口味、忌口、收藏、避雷、就餐、反馈及推荐历史作为一个整体覆盖账号副本。确认成功后点击“移除本机副本”，再“恢复到本机”，核对记录。仅移除本机副本时，服务器备份仍会保留。
3. 退出后确认游客收藏仍在，登录账号 B，核对看不到 A 的记录。停止服务仍可查看和修改当前本机资料。重新启动服务后，保持原内容重试，可验证手动备份不依赖持续联网。
4. 两台模拟器登录同一账号，均先恢复至第 1 版。在第一台修改后备份至第 2 版，第二台仍以第 1 版发起不同的修改，预期提示冲突，两端内容均不被强制覆盖。核对后可主动恢复最新版本，注意恢复会覆盖本机未备份的改动。
5. 在持有最新版本的设备点击“删除两端数据”并确认。在另一台尝试上传旧记录，预期发生冲突。恢复最新版本后记录为空。清除备份保留登录账号与版本号。单条本机记录的编辑或删除需要再次备份才会更新服务端。

## 已验证的服务端行为

```powershell
python -m unittest discover -s server -v
```

测试在临时数据库和随机本地端口运行，通过真实 HTTP 请求验证下列行为。服务测试不覆盖 Android 界面交互。

| 测试 | 验收重点 |
| --- | --- |
| test_role_and_ownership | 账号 B 和维护者对 A 的读取、写入、删除全部被拒绝。游客和自选角色的注册请求也受限 |
| test_logout_and_expiry | 重名、错误口令、退出后的原令牌与过期令牌 |
| test_retries_and_version_conflict | 相同请求重试不增加版本，同编号变更内容和落后版本被拒绝 |
| test_restore_after_delete_never_resurrects | 跨会话恢复、删除重试、旧备份重传被拒绝、再次登录后确认空状态 |
| test_no_invalid_snapshot | 缺失、无效或非对象 JSON 不得覆盖原版本 |

## 同步协议与限制

- `POST /v1/register` 和 `POST /v1/login` 接收 user、password。服务端保存独立盐和 scrypt 派生值，只存会话令牌的摘要。客户端令牌仅驻留进程内存，重启应用后需重新登录。在线退出请求 `POST /v1/logout` 撤销该会话，离线退出立即解除本机身份，未撤销的服务器令牌最多 8 小时失效。
- `GET /v1/data/{user}` 仅返回当前登录账号的最新副本。PUT 和 DELETE 均要求 Bearer 令牌、当前基准版本 base 及请求编号 requestId。PUT 另带 data，即应用导出的 JSON 字符串。服务端校验外层类型，应用在恢复前校验业务字段。请求体上限 2 MiB。
- 更新、版本递增和去重回执在同一个 SQLite 事务内执行。相同账号、操作、版本和内容生成相同的请求编号。冲突返回 HTTP 409。删除后仅保留递增的版本与无原文的回执，不提供旧版本回滚。客户端不能用过期版本自动覆盖最新删除状态。
- 课程环境通过 HTTPS 接入，模拟器本地调试使用 HTTP。不要将本地开发端口对外开放。SQLite 中的备份内容未额外加密，仅用虚构数据及独立测试口令。当前只支持一个最新副本，未做多版本灾难恢复、逐字段同步、后台自动合并或账号注销。
