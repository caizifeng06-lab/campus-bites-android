# 食间开发与发布

## 开发账号

在保存专用密钥的 Windows 电脑上运行以下命令。与队友协作时由对方自己生成密钥，管理员核对后把对方的公钥加入授权文件。不要传递私钥。

~~~powershell
ssh -o IdentitiesOnly=yes -i "$HOME\.ssh\campus_bites_CZF" CZF@129.204.130.104
~~~

登录后工作目录为 `/work`，其中有 server 和 app/src/main/assets。可使用 Python 3.11、SQLite、Vim、Git、curl 和 SFTP。首次使用建议先运行测试。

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
- 宿主机登录目录由 root 持有，登录 shell 和 ForceCommand 都指向 /usr/local/sbin/campus-bites-shell。脚本使用 Bubblewrap 隔离文件、进程和网络，只把 /srv/campusdev/work 作为持久可写目录映射到 /work。设备和临时文件独立。没有 sudo、宿主机网络或其他项目目录。工作区镜像 512 MiB，用户 slice 限制为 320 MiB 内存、60% 单核 CPU 和 64 个任务。
- 登录账号和应用账号独立。开发区更改不会直接发布。公网服务使用 campusbites 系统用户、单独的 SQLite 数据库和只读代码。开发者不能直接读取线上数据库、改动 Nginx 或重启公网服务。

## 管理员发布与回退

服务器使用 OpenCloudOS 9、Python 3.11、Gunicorn 27.0.1 和系统自带 SQLite。Nginx 的 HTTPS 虚拟主机只新增 /campus-bites/ 路由。campus-zones.conf 位于 http 层，campus-location.conf 由 api.qianban.cloud 的 HTTPS server 引入。通过 Unix 套接字转发，应用没有独立公网 TCP 端口。注册与登录合计每 IP 每分钟 12 次，允许短时突发。普通请求每 IP 每秒 6 次。Nginx 不缓存响应，也不向上游发送 Cookie。

1. 管理员在可信工作副本审查待发布的修改，先运行 `python -m unittest discover -s server -v`。保留上一版程序，涉及变更数据库结构时用 SQLite 的 .backup 做一致性备份，限制备份文件权限。不要把开发区脚本作为 root 执行。
2. 发布目录为 /opt/campus-bites，保留 venv。使用同一次提交中的 `server/server.py`、`server/catalog_store.py`、`server/wsgi.py`、`app/src/main/assets/szu.json` 和 `app/src/main/assets/nearby.json`，按原层级放入。所有者 root，文件 0644，目录 0755。0.4.0 启动时会导入 catalog_store 模块并在事务中初始化目录表，漏传模块会导致启动失败。数据库独立放在 /var/lib/campus-bites/sync.sqlite3，目录 0700，文件 0600。禁止用开发库覆盖。
3. 只更新业务代码时执行以下命令。改动 systemd 单元才需要 daemon-reload。改动代理配置时先 `nginx -t` 并确认通过，再 `nginx -s reload`。宝塔重建站点配置后也要核对 include 是否保留。

~~~bash
systemctl restart campus-bites.service
systemctl is-active campus-bites.socket campus-bites.service
curl --fail --unix-socket /run/campus-bites.sock http://localhost/health
curl --fail https://api.qianban.cloud/campus-bites/health
curl --fail --silent --show-error -G https://api.qianban.cloud/campus-bites/v1/catalog \
  --data-urlencode "day=$(TZ=Asia/Shanghai date +%F)" \
  --data-urlencode "campus=粤海" --data-urlencode "period=午餐" \
  --output /dev/null --write-out 'catalog HTTP %{http_code}\n'
journalctl -u campus-bites.service -n 20 --no-pager
~~~

4. 复核旧版菜单入口继续可用，当餐目录返回 200。用 Android 在「校园维护」检查已授权校区与未授权校区。旧版维护者默认未分配共享审核范围，管理员应逐人核实后再授予对应校区。参见[目录授权、迁移数量与测试结果](../catalog.md)。
5. 发布检查失败时恢复上一版程序及相应种子并重启。保留新增表及当前用户数据，恢复数据库备份前先核对备份后的用户变更。若要停止服务，同时停止 socket 和 service，避免套接字触发重启。移除该路由时仅撤下本项目的 include 和限流配置，保留其他站点的后续改动。

当前供课程测试，数据没有额外的静态加密或定时异机备份。开放注册不代表已验证学生身份。
