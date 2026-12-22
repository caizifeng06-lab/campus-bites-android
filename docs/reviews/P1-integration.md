# 食间 0.6.0 · P1 整体验证与修复记录

2026-12-22，应用和服务基准 `6239d4749ba38096d3954a14fcab3f9f5493685d`。按本次要求，先补齐 [P0 定向复验](P0-targeted.md)与[周边商家记录](P0-nearby.md)，再开发 P1，整体验证、修复并重新构建复跑。D19 至 D22 归档同一次集成结果，不计作四轮。正式分级轮次仍按[原表](../course/forms/分级迭代.csv)单列。

[32 项条件与实见](P1-acceptance.csv) · [100 份私有文件摘要](P1-evidence.csv) · [服务调用与复测](../delivery/P1-api.md) · [管理端交接](../delivery/web-api.csv) · [进度与关联问题](https://github.com/caizifeng06-lab/campus-bites-android/issues/56#issuecomment-7923550075)

- 关联任务：#11 #20 #13 #14 #15 #19 #16 #42 #41 #45 #53 #58
- 用户任务：学生想保留口味换一道菜，核对本餐条件，区分计划、下单与就餐，并与朋友协商地点。改价后能查到当时的消费金额。
- 保留与风险：保留有图首屏、校内供给和周边资料的区别、跳过建档和撤回入口。重点排查硬限制丢失、跨人泄露、错误记餐与新价覆盖旧账。
- 工程证据：final-build.log 的 56 项任务全部执行，Android 222 项无失败或跳过，Lint 无问题。server-final.log 338 项、tools-final.log 393 项均通过。ui4/result.json 的 11 个场景全部通过。
- 前后对照：同一每日菜单流程从 16 次滑动降至 0 次，报表从两个撤销入口变为一个。ui3 脚本虽通过，截图显示改手选后预算丢失。修复后 ui4 同时核对 12 元和花生限制。
- 设计与实装：沿用 P0 的主图、短理由、商家和预算差。demo-home.png 与 demo-fresh.png 显示同一位置的换口味入口、尝鲜状态及真实切换结果，plans-checked.png 主要操作未被底栏挡住。计划明细需下滑。
- 图片与演示：demo-nearby.png 保留来源标识与待核提示。explore-home.png 的固定库缺图时显示类别。过期撤图沿用 P0-targeted.md 和媒体服务测试，未重新逐屏演练撤图。
- 推荐与反馈：explore-locked.png 保留清淡并换成面食，explore-skip.png 和 explore-back.png 对照跳过、撤销及返回。register-return.png 重新登录仍是尝鲜选定，尚未记餐。
- 留存风险：双人采用一个 APK 加第二个授权会话，未测两部实体机。网页仅联调同笔改价。真人试点、现场核价、全部网页路由、正式分级轮次和生产签发不在本次结果中。
- 工程结论：通过
- 体验结论：已审阅
- 真人试点：未验证
- 正式上线：未验证

## 实装复核

API 35 临时设备，1440×3200、560 dpi、字号 1.0。全新安装 0.6.0 (6)，逐场景冷启动、独立临时数据库。固定校历为 2026-12-21 午餐，演示目录只用于 demo。私有目录 ui4/screens/ 下有 42 张设备原图与 2 张网页图，ui4/video/ 下有 11 段 720×1600 录像。已按采集记录核对文件摘要、尺寸及帧数记录。分享码、临时身份、原始日志与媒体不进公开仓库。

|任务|点按 / 滑动 / 手机请求|预期与实见，均通过|截图名，省略 .png|
|---|---:|---|---|
|[换口味](https://github.com/caizifeng06-lab/campus-bites-android/issues/11)|7 / 0 / 11|游客锁清淡，番茄滑蛋饭换为 13 元菌菇汤面，跳过可撤销，能返回熟悉模式|explore-home、explore-locked、explore-back|
|[一句话选餐](https://github.com/caizifeng06-lab/campus-bites-android/issues/20)|5 / 0 / 7|十五以内、清淡、不要花生，核对后生效，撤销可恢复|spoken-parse、spoken-filtered、spoken-undo|
|[口味报表](https://github.com/caizifeng06-lab/campus-bites-android/issues/13)|12 / 1 / 24|先记餐，再手录和删除订单。订单 0 → 1 → 0，吃过保持 1，喜欢为 0|report-meal、report-order、report-deleted|
|[清单](https://github.com/caizifeng06-lab/campus-bites-android/issues/14)|12 / 0 / 15|从详情新建私密清单，预览后分享，第二账号复制成功。撤回后再开原码被拒|lists-create、lists-preview、lists-shared、lists-revoked|
|[每日菜单](https://github.com/caizifeng06-lab/campus-bites-android/issues/15)|8 / 0 / 10|生成午餐草稿、私密保存、开餐复核，返回已核对价格、供应与口味|plans-draft、plans-saved、plans-checked|
|[一起吃](https://github.com/caizifeng06-lab/campus-bites-android/issues/19)|10 / 0 / 14|第二账号加入，提议一食堂后各自确认，手机刷新显示全员已确认|rooms-waiting、rooms-proposed、rooms-agreed|
|[食堂热度](https://github.com/caizifeng06-lab/campus-bites-android/issues/16)|8 / 0 / 14|分别同意浏览和吃过统计，少样本不显示人数。两项分别撤回|heat-views、heat-both、heat-off|
|[两端改价](https://github.com/caizifeng06-lab/campus-bites-android/issues/58)|12 / 1 / 29|手机先记 10 元，经应用链接重开详情提价，另一账号在网页核对差异并批准。网页队列归零，手机重查已采纳，新价 11 元，原回执仍为 10 元|cross-ten、cross-proposal、web-diff、web-updated、cross-approved、cross-eleven、cross-frozen|
|演示目录|5 / 0 / 21|9 元牛肉炒河粉换到 10 元西红柿炒蛋，理由提示换成饭类，再进发现查看周边店|demo-home、demo-panel、demo-fresh、demo-nearby|
|注册与回访|14 / 1 / 31|新用户跳过建档，尝鲜选定后退出再登录，历史保留，选定未自动记餐|register-onboarding、register-chosen、register-return|
|故障恢复|6 / 2 / 7|强制返回一次 503，提示本餐条件未更新，改用手选后仍勾选 12 元及花生，应用后首页两项都生效|retry-recoverable、retry-manual、retry-recovered|

合计 99 次点按、5 次滑动、183 次代理请求。计数以设备动作及手机代理记录为准，不含键盘输入、应用链接启动、网页动作和第二账号直调。仅最后一项有一次预设 503，其余请求均为 200。100 句冻结输入中，60 句明确输入字段全对，40 句歧义或不支持输入按预期处理，未发现硬限制静默漏掉。该次本机解析中位数 87 微秒，P95 为 173 微秒，不含联网。

## 定位与回溯

|入口与变更提交|发现问题、处置与复测|
|---|---|
|[尝鲜](P1-explore.md) 088337b、eecba9f，口语 e159584|red11.log 至 green11.log 覆盖近 30 日边界、过敏、选择与就餐分离。口语使用本地规则，用户确认后走同一服务筛选。|
|[手选恢复](P1-manual.md) 6239d47|ui3/screens/retry-manual.png 暴露手选重新读取旧条件。manual-red.log 先断言 12 元被选中并复现失败，再带入可编辑草稿。manual-green.log 中 8 项通过，最终 APK 实际应用并检查结果。|
|[订单](P1-orders.md) 81087eb，[清单和计划](P1-lists.md) 74bde76、6d47894|red13.log 至 green13.log 覆盖订单隔离、同笔合并和撤销。初次构建缺计划接口，补齐后修正清单测试对子节点的定位，增加可操作状态断言。|
|[共同食堂与热度](P1-room.md) e184825，导航 3d4665c|ui1 换库时上一场进程仍发请求，引发 401。ae0aa71 在换库前停止本场进程并逐场校验全部 HTTP 状态。|
|[界面调整](P1-compact.md) ae0aa71|ui1 菜单草稿到开餐复核累计滑动 16 次，操作区移至上方后为 0 次。保留最大滑动次数断言。删除报表重复撤销入口并验证数量。|
|[管理服务](P1-admin.md) a2cbb6f、[回避](P1-media-conflict.md) 2f4dc79、[迁移](P1-collisions.md) 534c1b4|除本申请外还检查同图举报关系。同名窗口迁移由错误允许改为 409。改名后清单重读新名称。权限、过期、审计和恢复见服务专项。|
|[目录交接](P1-catalog-boundary.md) c736902|tools1.log 将全部 150 条参考与 34 条校内资料混比。保留校内逐项相等断言，另验两页并集、无重复及 116 条周边待核。tls2.log 和工具全量通过。|

## 隔离复现与回退

使用 [SDK 和证书准备说明](../050/review.md) 和 [演示说明](../delivery/demo.md)。仅演示可运行仓库根目录的 RunDemo.cmd。完整复验使用独立的仓库外临时目录，需本机 Edge、Node、pnpm、空闲的实验端口 5584、5191 和 18765。控制台取同一提交的未改动副本，凭据由脚本临时传入。不要使用真实服务配置。

~~~powershell
$lab = Join-Path $env:TEMP ("campus-p1-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $lab | Out-Null
git archive --format=zip --output="$lab/console.zip" HEAD console
Expand-Archive -LiteralPath "$lab/console.zip" -DestinationPath $lab
pnpm --dir "$lab/console" install --ignore-scripts --no-frozen-lockfile
python tools/experience.py start
.\gradlew.bat --offline --console=plain --continue assembleDebug testDebugUnitTest lintDebug --rerun-tasks
python -m unittest discover -s server -v
python -m unittest discover -s tools -v
python tools/p1_android.py "$lab/ui"
python tools/web_contract_table.py
python tools/experience.py check --base dd1209c
~~~

各步返回码必须为 0。用新输出目录复跑失败路径，例如在命令末尾追加 retry。检查 result.json、tests 下的设备动作、screens 原图和 video 录像，脚本通过后仍需看图。APK SHA-256 为 `fdfdf51667fa22386899c45b5c2a0e30439c851c932c346f6de0159162ed0aac`，仅用于匹配本地证书的隔离服务。

数据库只在隔离副本初始化，已有记录按原成交快照读取。复现旧版时先停止临时服务，再用目标提交与同版的独立库副本一起启动。不得将旧权限逻辑直接接到新库，也不要通过删表或改审计记录回退。需纠正已审核业务数据时走反向申请与独立复核。未执行线上迁移或部署。
