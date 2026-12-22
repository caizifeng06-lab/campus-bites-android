# campus-admin.qianban.cloud 联网演示包

仅用于单独的食间演示服务。原有 Android 正式接口和线上数据库不变。此包没有生产密钥，没有现成口令，只有失效了所有登录凭据的合成目录和审核台代码。不要把整包或 code、seed、state、accounts.json、SHA256SUMS 放到网站根目录。只有 site 目录中的文件可作为网页静态资源。

## 管理员接入

1. 用受控的服务器文件传输渠道把压缩包放在非网站私有目录，比对随交接单提供的 SHA-256。使用独立低权限账号在一个新目录解压，本示例为 /srv/cb-admin/candidate。该账号需有私有目录的读写权限。先执行下列命令。检查程序创建临时库，在本机随机回环端口核对登录、价格审核、权限和退出，结束后清理。
2. 创建隔离演示库。初始化仅允许新路径，不能重复覆盖。accounts.json 是该次新生成的四个维护账号，仅通过受控渠道交给负责人，接收后从服务器私有状态目录移出，禁止发到仓库、聊天、工单或日志。review_a 与 review_b 为粤海维护者，review_c 为丽湖维护者，operator_a 另有用户授权权限。
3. 用管理员批准的 Python 3.11+ WSGI 运行环境启动独立服务。下列启动命令用 Gunicorn 示意，需管理员先提供该运行环境。不要使用 Android 正式进程。演示业务时间从首次初始化的样例日午餐开始按秒推进，重启后保持，供给可能过期。要重新演练请新建独立 state，不要清空旧库。账号会话和限流使用真实时间。

~~~sh
umask 077
cd /srv/cb-admin/candidate
sha256sum -c SHA256SUMS
python3 -B verify_host.py "$PWD"
python3 -B code/console/connected_service.py init --state /srv/cb-admin/state --seed "$PWD/seed.sqlite" --sha256 "$(cat seed.sha256)"
CB_CONSOLE_STATE=/srv/cb-admin/state gunicorn --chdir "$PWD/code/console" --bind 127.0.0.1:18835 --workers 1 --threads 1 --timeout 30 hosted:application
~~~

4. 将上一步最后一条命令配置为独立受管服务，只监听回环端口。给该站点增加来源限流、访问限制和脱敏日志。服务自身也限制频率。不记录口令、Authorization、请求体或响应体。
5. **先接代理并核验，再切换网页。** 将 site.conf 合入该域名已有 HTTPS 配置，保留完整 /console-api/ 前缀，替换原 CSP 中的 connect-src 'none'，检查子路径覆盖、重复响应头与静态缓存。旧 /_lab/ 继续拒绝。校验配置成功后由管理员重载。未登录访问 /console-api/v2/admin/session 应返回 401 JSON，访问 /console-api/v2/bootstrap?campus=%E7%B2%A4%E6%B5%B7 应返回 200 JSON，登录和错误响应均不得回退为 HTML。通过 HTTPS 检查首页 CSP 和签发域名。参考 [Nginx 代理路径规则](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_pass) 与 [CSP 连接策略](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy/connect-src)。
6. 获得发布授权后由站点维护人备份现有 dist，将同一包的 site 内容完整放入静态候选目录，运行 console-site check，核对版本后执行 console-site publish。用无痕浏览器打开 https://campus-admin.qianban.cloud/ ，登录后检查 13 项导航分权、目录图、待核价、审核日志与退出。维护者看不到用户授权。刷新需重新登录。禁止把模拟角色和开发代理接入公网。

## 回退

保留原站点配置、原静态页面和所有依赖。若切换失败，维护人核对 console-site status 确认上一版后执行 console-site rollback，复核原首页摘要。管理员恢复站点配置、关闭新增演示服务。状态目录留在独立私有区按权限处置，不导入正式库。不把静态页正常显示、开发区通过或打包成功当成公网联调成功。
