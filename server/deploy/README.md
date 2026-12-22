# 食间开发与发布

当前主机的 Android 服务已有项目级发布权限。[CZF 命令、版本发布、回退与 AI 设置](production/README.md) 记录实际边界。以下开发区与正式库相互隔离。

## 开发账号

在保存专用密钥的 Windows 电脑上运行以下命令。与队友协作时由对方自己生成密钥，管理员核对后把对方的公钥加入授权文件。不要传递私钥。

~~~powershell
ssh -o IdentitiesOnly=yes -i "$HOME\.ssh\campus_bites_CZF" CZF@129.204.130.104
~~~

登录后工作目录为 `/work`，先确认独立目录中的完整 server 模块与版本。运行时不再使用 APK 资源目录。可使用 Python 3.11、SQLite、Vim、Git、curl 和 SFTP。原环境说明不保证新版依赖齐全。以下仅验证隔离服务连通，未迁移的空库不能提供有效目录。

~~~bash
cd /work
python3 -m unittest discover -s server -v
python3 server/server.py serve &
pid=$!
curl --retry 3 --retry-connrefused http://127.0.0.1:8765/health
curl 'http://127.0.0.1:8765/v1/menus?limit=1'
kill "$pid"
~~~

每个 SSH 会话有自己的回环网络，请在同一会话中启动服务并请求。文件跨会话保留。开发数据库为 /work/CampusBites/sync.sqlite3，仅供测试。通过 SFTP 在本机和开发环境之间传递源文件。在本机合并修改并提交 Git，避免把数据库和密钥放入仓库。

~~~powershell
sftp -o IdentitiesOnly=yes -i "$HOME\.ssh\campus_bites_CZF" CZF@129.204.130.104
~~~

在 SFTP 中使用 `ls /work/server` 查看文件，使用 `get /work/server/server.py server.review.py` 下载一份待审代码。上传前检查目标文件，避免覆盖队友修改。

## 权限边界

- 专用账号只接受公钥。管理员维护 /etc/campus-bites/CZF.authorized_keys，每行以 `restrict,pty ` 开头，紧接完整公钥。SSH 配置见 95-campus-bites.conf，禁用端口、代理和 X11 转发。
- 宿主机登录目录由 root 持有，登录 shell 和 ForceCommand 都指向 /usr/local/sbin/campus-bites-shell。脚本使用 Bubblewrap 隔离文件、进程和网络，只把 /srv/campusdev/work 作为持久可写目录映射到 /work。设备和临时文件独立。交互终端没有通用 sudo、宿主机网络或其他项目目录。工作区镜像 512 MiB，用户 slice 限制为 320 MiB 内存、60% 单核 CPU 和 64 个任务。
- 登录账号和应用账号独立。开发区更改不会直接发布。公网服务使用 campusbites 系统用户、单独的 SQLite 数据库和只读代码。受限终端不能直接读取线上数据库或改动 Nginx。CZF 通过固定的 SSH 命令操作这一项服务。

## 管理员发布与回退 · 0.5.0

以下是此前的管理员操作规程，当前生产命令见页首。原主机配置见 [0.4.0 存档](https://github.com/caizifeng06-lab/campus-bites-android/blob/1beef199e448b22560f57f55f451a0be9cc72ec7/server/deploy/README.md)。不得沿用旧的几文件复制和 Android 种子发布方式。以下步骤仅供获授权管理员，不构成发布记录。

1. 确认路由、证书、限流、身份与校区授权，核实目标运行环境和完整服务模块。隔离目录先演练 [公开资料](../../docs/050/migration.md) 与 [账号](../../docs/050/private-migration.md) 迁移。迁移工具需要固定历史提交和完整 Git 历史，业务进程无需读取旧工程。
2. 冻结旧端写入，做一致的 SQLite 在线备份，保护数据库、密钥与审计。预览新增与异常，对账目录、媒体、配置、个人 UID 与删除版本，重跑验证幂等和外键。不要以开发库覆盖生产库。
3. 核对 /health 的 initialized、/v2/bootstrap、两校区目录、匿名与登录权限、双端变价和旧请求冲突。检查 HTTPS、网关与访问日志。未满足条件不得切流。
4. 未提交事务回滚。已有新写入时保护回执、审计与删除版本，在隔离副本评估兼容后按版本更正。不得盲目恢复旧库或重开旧整包写入口。回退后复验读写与双端。
5. 真实身份认证、备份策略和数据清除期限需由管理员另行确认。自动合并 main 不授权生产上线。
