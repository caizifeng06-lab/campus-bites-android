# P0 修复后的定向复验

本次以 [R02 原表](P0-R02.csv) 为基线，只复查发生失败的条件、修改涉及的邻近路径和新增反例。原始结论保持可追溯。未修改的通过项沿用当时的证据。[定向明细](P0-targeted.csv) 可按编号与原表对照。[本次操作记录](P0-R03.md) 保留了调整范围前的运行情况。

状态统计放在下表。按故事计与按测试行计的范围不同。72 项是 18 条故事的验收条件。其余是任务、业务回归和现场项目。

| 统计口径 | 沿用 R02 通过 | 失败项定向通过 | 暂停全量 | 待现场 |
| --- | ---: | ---: | ---: | ---: |
| 18 条故事的 72 项条件 | 60 | 12 | 0 | 0 |
| 含任务、回归及现场的 132 行 | 100 | 27 | 2 | 3 |

**P0 的 27 个原失败项均已定向复验通过。** 另外两项原受阻检查 OLD-SUITE 和 OLD-HANDOFF 要求完整同版回归与签发。按本次只复测修改部分的范围暂停，保留原状态。本次没有新增一次完整通过记录。以下分项说明所用包和证据，包含中断与续测。

## 证据与复核

路径均相对独立证据目录 `rounds/P0/R03/tests/`。原图、录像、临时库、测试证书与日志保留在本机。对外只提供文件名、摘要、操作和观测值。

- R02 基线 ee82524。R03 最初的隔离包来自 d41f4db。校验过原始清单的 PAIR、FAULT、键盘和试算证据沿用这一版本。
- 退出对比修复后，用 dcf6fcb 构建 0.6.0 隔离调试包。SHA256 为 `a00b7facc3f1fe7cd5edf0c241a14bdd4e7e387377db0780cf43cee91000eca5`。签名与 0.4.0 一致，关闭明文和备份，只信任本次隔离服务。见 `target-apk/checked.json`。
- d5a09f4 修复异常图片授权恢复。f2592f0 与 0f76089 增加针对失败原因的检查。已对比 app 源码、APK 摘要及隔离证书。以下分开注明使用的服务版本。
- 高清手机为 API 35，1440×3200、560 dpi、字号 1.0。大字用 320、390、600 dp 的指定场景。辅助焦点及点击结果不代替真人读屏体验。

### 核对结果

| 路径 | 原偏差与本次实测 | 定位 |
| --- | --- | --- |
| 建档 | 空白保存先询问，继续填写无写入。提交丢响应后仍保留 12 元。编辑、清除、撤销和重登预算依次为 18、15、18、18 元，修订 2、3、4、4。9 段录像均有多帧。 | [#6](https://github.com/caizifeng06-lab/campus-bites-android/issues/6#issuecomment-7928393568) |
| 供给 | 修复同秒回退延长凭据。第 59、60、61 秒严格避花生两组均为 1、0、0 道。改价格不续配料期限。过期写入 409。 | [#1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1#issuecomment-7926686006) |
| 图片 | dcf6fcb 的详情、推荐历史静置撤图。a24a7dd 的首页与就餐记录在拦住响应 3.521 和 3.873 秒期间也自动撤图。模拟恢复异常期限，原图和缩略图各 404，客户端不重取，仍 1 餐 9 元。双倍字尚未授权不能提交，取消上传 0 次。 | [#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45#issuecomment-7932185061) |
| 对比 | 390 dp 原退出键只露出 32.5 dp，修复后为 50 dp。320 和 600 dp 双倍字滚动前后都是 64 dp。访客从两列选一列，取消登录仍在原选择，个人写入 0。 | [#12](https://github.com/caizifeng06-lab/campus-bites-android/issues/12#issuecomment-7931895741) |
| 布局与辅助操作 | 原 9 组键盘与 18 次返回保留。正常字号主图高占 24.8%。两库均可从菜名依次聚焦价格、窗口、理由、选定和取消。双倍字 390 dp 首帧理由只露出 2 px，保留标记。上滑一次可读完整理由，操作画面理由及主按钮采样对比度分别为 13.83 和 5.91。宽屏分栏独立滚动。 | [#48](https://github.com/caizifeng06-lab/campus-bites-android/issues/48#issuecomment-7931313754) |
| 断网 | 取消收藏断网、避雷丢响应均核对原单号，只写一次。游客遇到 10 元变 11 元，重新选择后取消无写入，另两账号未改。 | [#8](https://github.com/caizifeng06-lab/campus-bites-android/issues/8#issuecomment-7927431659) · [#9](https://github.com/caizifeng06-lab/campus-bites-android/issues/9#issuecomment-7931665091) |
| 评价 | 旧稿收到 409 后连点零新增写入。店铺端读取 503 后仍不能重提，刷新读回本人 5 星，重新确认 3 星后 4.2 分、5 人。同名他店与私人账本不变。 | [#60](https://github.com/caizifeng06-lab/campus-bites-android/issues/60#issuecomment-7930867524) |
| 记餐 | 正常字号一键直记只写一餐，试算 0 次。320 dp 双倍字 5 次主动试算，保留与解除本餐忌口的后续推荐不同。两键完整高 52 dp，间隔 12 dp。双击只写 1 餐，撤销后 0 餐。 | [#4](https://github.com/caizifeng06-lab/campus-bites-android/issues/4#issuecomment-7927054872) |

## 如何复验与回退

- 交互演示用 [RunDemo.cmd 说明](../delivery/demo.md)。程序只使用一次性设备和本机 HTTPS，退出后销毁临时环境。隔离包连接 `https://127.0.0.1:9443/`，需要匹配的证书与端口映射。不要安装到日常设备。
- 按失败条件选择下方对应操作。每条设备命令都使用新的外部证据子目录，各任务串行。定向结果单独保存，不计入完整轮次。
- 服务端兼容既有 SQLite 表，没有新增迁移。回退界面用上一份同签名隔离包和匹配的临时服务，重建合成数据。保留过期授权校验，禁止通过恢复错误期限重新发布图片。生产库和生产服务无变更。
- [实地试点表与演练步骤](../delivery/field.md) 单列。未替代真实核价、真人试用与观察期，也未执行 P1、P2、控制台开发或发布。

### 定向复验命令

在干净工作树使用与目标一致的隔离 APK 和匹配的临时 HTTPS 证书。下表的 OUT 是各次独立的新目录，不能指向仓库或既有证据。每次只运行相关的一条。保留服务单测的临时库模式。设备命令成功后仍需要目检截图和录像。

| 受影响的操作 | 复验入口 |
| --- | --- |
| 授权异常恢复 | `python -m unittest discover -s server -p test_restored_grants.py -v` |
| 供给到期 | `python -m unittest discover -s server -p test_supply_boundaries.py -v` |
| 断网与重选 | `python tools/pending_writes.py OUT` |
| 双端图片 | `python tools/home_journal_expiry.py OUT` |
| 窄屏对比 | `python tools/target_adapt.py OUT --narrow-compare` |
| 演示首页辅助操作 | `python tools/target_layout.py OUT --primary-only` |
| 窄屏试算 | `python tools/target_receipt.py OUT --trial-only` |
| 店铺冲突 | `python tools/target_review_conflict.py OUT` |

### 中断和续测对照

- 窄屏对比先看 `target-adapt run-01` 和 `target-adapt-02`，后者的两项授权和宽屏对比完成。窄屏对比按 `target-adapt-03` 判定。
- 适配检查以 `target-layout` 的三个双倍字和固定库为准。演示主机辅助操作只取 `target-layout-02`。两批的原图哈希与测量分别在同名前缀的 `-pixels.json`。首帧 2 px 区域不计有效采样。
- 过期图片的首页刷新首次未定位，保留 `home-journal-expiry`，复测见 `home-journal-expiry-02`。
- 原始 `target-receipt` 的直记完成。窄屏依次在调整条件滚动和分行预算处中断，见原目录与 `target-receipt-02`。只采用 `target-receipt-03` 的试算、重复保存与撤销结果。
- [证据摘要](P0-targeted-sha256.csv) 对照原始文件。历史截图与录像使用说明见 [R03 记录](P0-R03.md)。包含失败尝试的录像也保留，文件可解码并不代表操作通过。

## 历史复验的范围索引

以下为独立审计后补的字段摘要。仅定位上文既有证据，未重跑或变更冻结结果。新包另见 [专项整改](Audit-delivery.md)。

- 关联任务：#45、#50、#56 与原表 27 项失败后的定向复测。
- 用户任务：复查退出对比、撤图、就餐记录和多端状态，防止撤销图片后继续显示。
- 保留与风险：保留原 R02 结论与失败过程。原表两项全量工作仍暂停。
- 工程证据：P0-targeted.csv、P0-targeted-sha256.csv 和 target-apk/checked.json 记录旧版分批实测。
- 前后对照：R02 的原失败按定向表逐行回查，27 项定向通过。旧版未获得额外一轮完整通过。
- 设计与实装：原 P0-R03.md 及上文大字与高清设备证据供历史对照。本摘要未重新审阅旧屏。
- 图片与演示：上文 #45 记录原图和缩略图撤回、静置自动撤图和取消上传。
- 推荐与反馈：推荐历史撤图不改变私人就餐记录，原有 1 餐 9 元仍保留。新推荐解释见 Audit-ranking.md。
- 留存风险：证据对应多个旧构建。旧套件与正式交接暂停，三项现场检查仍待执行。
- 工程结论：未验证
- 体验结论：未验证
- 真人试点：未验证
- 正式上线：未验证
