# CZF 操作食间 Android 后端

生产入口为 https://api.qianban.cloud/campus-bites/ 。该进程也承载正式网页的管理接口，发布和重启会同时影响两端。控制台静态站、网关、管理账号和 Nginx 由管理员维护。每个动作从自己电脑发起一次 SSH 连接，登录后的 /work 终端只用于开发。不要发送私钥。

## 日常使用

在仓库根目录打开 PowerShell。若专用密钥文件名不同，按实际位置调整。

~~~powershell
$key = "$HOME\.ssh\campus_bites_CZF"
$hostSpec = 'CZF@129.204.130.104'
function Invoke-CampusApi([string]$Action) {
    ssh -T -o IdentitiesOnly=yes -i $key $hostSpec "campus-api $Action"
    if ($LASTEXITCODE -ne 0) { throw "campus-api $Action 失败" }
}
Invoke-CampusApi status
Invoke-CampusApi logs
Invoke-CampusApi ai-status
~~~

| 动作 | 效果 |
| --- | --- |
| status | 查看运行状态、重启数、当前和前一版本包摘要、源码版本及引导检查 |
| logs | 最近操作审计及服务事件，异常或慢请求只给路由类别、状态码和耗时，时间为 UTC |
| check | 校验候选包，在无网络的隔离目录安装依赖，用数据库副本试迁移和检查权限 |
| backup | 在线一致性备份，返回备份编号，保留最近 10 个快照 |
| deploy | 只切换与上次预检摘要相同的候选，重新试迁移、暂停写入、备份、迁移、启动、检查 |
| migrate | 用当前版本重复执行迁移，包含备份和短暂维护。通常 deploy 已完成这一步 |
| restart | 重启并探测服务，进程用量归零 |
| rollback | 检查前一版能读取当前库后回退代码，保留新写入。首次从旧版升级没有兼容的前一版 |
| ai-status / ai-config / ai-key | 查看配置和密钥存在状态，或从标准输入更新设置，重启生效 |

## 发布新版本

只使用已审核的提交，先备份开发区同名文件。脚本从当前 Git HEAD 打包，未提交的改动不会上传。临时包保存在系统临时目录。上传期间与队友协调同一个候选槽位。

~~~powershell
git status -sb
git log -1 --oneline
$pkg = Join-Path $env:TEMP ("cb-" + [guid]::NewGuid() + ".tar.gz")
python server/deploy/package_api.py $pkg
if ($LASTEXITCODE -ne 0) { throw '打包失败' }
scp -o IdentitiesOnly=yes -i $key $pkg ("${hostSpec}:/work/production/candidate.tar.gz")
if ($LASTEXITCODE -ne 0) { throw '上传失败' }
Invoke-CampusApi check
~~~

确认输出的 package 与本机 SHA-256 一致且 rehearsal=ok，再执行下列操作。每个版本有独立虚拟环境。新增依赖时，打包命令末尾加 `--wheels <离线目录>`，包含完整依赖树，使用已核准的 Python 3.11 Linux x86_64 兼容 wheel。仅安装本包提供的二进制分发，不在线解析或运行源码构建。新迁移脚本、资源目录、入口约定变化要先由管理员同步打包清单和检查程序。

~~~powershell
Invoke-CampusApi backup
Invoke-CampusApi deploy
Invoke-CampusApi status
Invoke-RestMethod 'https://api.qianban.cloud/campus-bites/health'
(Invoke-RestMethod 'https://api.qianban.cloud/campus-bites/v2/bootstrap').schema_version
~~~

预期 initialized 为 True、schema_version 为 2。失败先看 logs，不要反复提交。切换期健康检查失败会尝试自动恢复原代码和库。发布后出现问题且 status 有 previous 时，执行 `Invoke-CampusApi rollback`，再查状态和引导。无兼容版本、结构不兼容、未能恢复或持续 503 时，把时间、备份编号和脱敏日志交管理员对账。不要用旧库覆盖新写入。

## AI 设置

当前关闭、无密钥，单进程默认 30 次、单次超时 12 秒。额度范围 1–10000，超时范围 1–20 秒，重启会重新计数。调用失败也可能计费。进程计数不能代替供应商预算控制。获准使用真实模型后，使用受保护的本地终端，避免把密钥放入命令行、历史、聊天或仓库。

~~~powershell
$secret = Read-Host 'DeepSeek Key' -AsSecureString
try {
    [Net.NetworkCredential]::new('', $secret).Password | ssh -T -o IdentitiesOnly=yes -i $key $hostSpec 'campus-api ai-key'
    if ($LASTEXITCODE -ne 0) { throw '密钥未更新' }
} finally { $secret.Dispose() }
~~~

下例保存关闭状态。授权启用时把 false 改成 true，先确认供应商预算和用户确认流程。每次修改后重启，并以公网 bootstrap 是否出现 mealAssistant 核实实际开关。

~~~powershell
'{"enabled":false,"limit":30,"timeout":12}' | ssh -T -o IdentitiesOnly=yes -i $key $hostSpec 'campus-api ai-config'
if ($LASTEXITCODE -ne 0) { throw '配置未更新' }
Invoke-CampusApi restart
Invoke-CampusApi ai-status
~~~

## 管理员维护

- 正式站配置见 live-console.conf。仅发布 dist-live 的页面、SVG 和 assets，变更版本号时替换配置中的静态目录。先备份、核对包摘要并检查 nginx -t，再重载并运行 verify-site.mjs --live。首个管理身份已建立，严禁重复初始化。first_admin.py 只适用于首次安装的空管理体系，必须以服务用户从标准输入读取两行凭据，不接受已有维护者或授权员。
- 主机沿用现有 systemd socket、服务账户和项目反代。production.conf 是服务覆盖配置，根目录使用最小文件视图，绑定只读程序、设置、密钥及可写的项目状态目录。仅通过 campus-provider.socket 向固定上游 api.deepseek.com:443 转发 TLS，证书由客户端验证。配置存于 /etc/campus-bites/assistant.json 和 assistant.key，root 持有，服务组只读。允许发布业务代码即信任发布人可在该服务内处理业务数据和密钥，不能把发布权限授给不受信任的人。
- /usr/local/sbin/campus-api 与 /opt/campus-bites/ops 中的 worker.py、runtime.py、provider.py、production.conf、从 console/ 复制的 gateway.py 均由 root 维护。grant.py 为现有受限 shell 增加固定命令并用 visudo 核验。不要以仓库旧 shell 全量替换线上版本。/opt/campus-bites/venv 为基础环境，migration.git 仅供固定历史来源 1beef19 的迁移读取。发布内容按摘要封存，候选目录不接受上传的链接。/var/log/campus-api.log 只记录动作、版本、结果与备份编号。
- /var/backups/campus-bites 下的 generation 目录保留切换前数据库及故障代。定期核对空间、异地备份策略与保留期。异常中断若遗留 /etc/campus-bites/updating，先核验进程、版本链接、最新库及写入差异，再由管理员解除维护。磁盘剩余不足 3 GiB 时发布工具停止新备份和切换。
- 回退演练可在专用 Linux 主机执行 `python3.11 -IB test_release.py`，测试只使用临时目录和替代的服务控制函数。新机器仍需部署系统账户、基础环境、挂载与系统服务，不能直接运行 grant.py 代替初始化。
