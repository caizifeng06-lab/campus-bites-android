# 美团订单列表与演示账号复核

2026-12-22，基线 4e3e628 上的开发工作树。对应 [US17](https://github.com/caizifeng06-lab/campus-bites-android/issues/17)、[US13](https://github.com/caizifeng06-lab/campus-bites-android/issues/13)、[演示目录](https://github.com/caizifeng06-lab/campus-bites-android/issues/53)。本记录区分真实图片本机识别、虚构图片实装操作与演示数据三组证据。

- 关联任务：#17 #13 #53 #25 #26 #16
- 用户任务：学生把自己选定的美团历史订单截图批量补入报表，能裁掉隐私信息、逐笔核对与删除，订单不改变已吃、喜欢或口味。
- 保留与风险：保留手录订单和就餐独立计数。重点预防误收配送或优惠数字、跨行错配、缺日期时填写今天、重复计数和未获同意传图。
- 工程证据：red.log 先复现缺模块，red429.log 复现并发忙时缺退避秒数。初次修复后 ocrtests.log 中 9 项通过。red-recrops.log 再复现同店改裁后漏提示，green-recrops.log 中 11 项通过。OrderScanTest 的 4 项通过。demo-suite.log 中 11 项通过。android1/result.json 记录 18 次请求均为 200。
- 前后对照：原入口只能逐笔手录，现支持从订单列表一次生成多笔待确认草稿。3 张授权样本的 9 笔订单均有店名和金额，其中 5 笔有菜名候选。另 4 笔不猜商品全名。
- 设计与实装：沿用现有紧凑报表和手录按钮样式。orders-before.png 显示识别入口，orders-review.png 可同时看到三笔与确认操作。orders-duplicate.png 显示三笔已导入提示。
- 图片与演示：系统选图器中的 orders-pickercancel.png 和 orders-cropcancel.png 只用程序生成的截图。取消后识别请求为 0。接收端只读取用户同意的裁剪 JPEG，未上传用户原图。菜单原图和空图规则不改。
- 推荐与反馈：orders-saved.png 显示三笔美团订单、零餐吃过和零餐喜欢。orders-deleted.png 显示两笔订单、零餐吃过。新游客首选仍为牛肉炒河粉，清淡预算 9.50 元命中清汤抄手。
- 留存风险：三张订单列表未提供完整日期餐次，除金额外没有逐字段人工真值。未覆盖美团所有主题、订单详情页、长图、任意屏宽及其他平台。真人修改耗时与正式服务另验。
- 工程结论：通过
- 体验结论：已审阅
- 真人试点：未验证
- 正式上线：未验证

## 原始需求与实测证据

[原始需求对照 P63–72、83、B03](../next/04-原始需求对照与验收.md) 要求裁图、确认、回查、去重和删除。[外部接口约束](../next/P2外部接口.md) 将订单与价牌分开。此处完成 US17 的美团订单识别，US18 的价牌变更未纳入本结果。

| 条件 | 预期和操作 | 实见 | 证据 |
| --- | --- | --- | --- |
| US17-01 | 登录后从记录进入口味报表，选图并取消 | 系统选图器只授予所选内容。取消后无识别请求，账本不变，手录入口仍在 | orders-before、orders-pickercancel、orders-cropcancel |
| US17-02 | 裁剪、同意识别、逐笔修改或移除 | 虚构样本三笔实付分别为 9.50、8、12.30 元。日期、按时段推定的餐次均与样本一致。两笔菜名正确，一笔低置信留空。实装移除一笔再恢复，订单编辑另测服务 | orders-review、test_order_import.py、OrderScanTest.kt |
| US17-03 | 确认前查账本，确认后重复选同图 | 确认前 0 笔，确认后 3 笔，同图再选未新增。就餐和喜欢未被自动写入 | orders-saved、orders-duplicate |
| US17-04 | 查看记录，删除一笔，查账本和存储 | 删除后 2 笔。识别接口不落图库、账本、原文或图片。账本保留用户确认字段、去重摘要及撤销所需历史 | orders-details、orders-deleted、check_order_samples.py |

**实装证据**保存在本机受控目录 ocr/android1。应用版本 0.6.0，API 35，1440×3200，560 dpi，字号 1.0。设备只用临时 5584，APK SHA-256 为 `226e7410f01a591a2f89efb167aaa1f08c290f5561a7297320a1648afd3c3b0d`。在该次实装之后，客户端对裁剪提示补充了订单号提醒，服务端另对同店相似提示做了专项回归。最终集成包摘要以总报告为准。

共 21 次点按、1 次滑动，包含系统选图器。代理识别 2 次，全部请求 18 次。tests/orders-device.json 的 12 张 1440×3200 PNG 和 1 段 720×1600 录像均已核对 SHA-256。截图在 screens/ 下，表中省略 .png。录像为 video/orders-001.mp4。首次裁图画面到核对画面约 20.2 秒，第二次到重复提示约 8.6 秒，两者都包括脚本等待、录屏与截图。实机压力下服务响应时间有波动。该回放未用真人私有图片。

## 真实样本的独立测量

三张 1280×2774 的美团历史订单列表仅在本机处理。使用与应用一致的默认纵向范围 14% 至 91%，重编码 JPEG 后直接调用隔离 WSGI 接口。另将原尺寸图片交给本地同一识别引擎复核。没有将图片或识别结果发送给外部模型，没有保存真实订单。对比时只统一字符全半角和空格，匹配同张图中自上而下的列表位置。

| 样本序号 | HTTP | 耗时 | 订单 | 店名候选 | 金额候选 | 菜名候选 | 跨尺度一致的菜名 | 日期与餐次 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 200 | 5.44 秒 | 3 | 3 | 3 | 2 | 2 | 均留空 |
| 2 | 200 | 5.60 秒 | 3 | 3 | 3 | 1 | 0 | 均留空 |
| 3 | 200 | 5.91 秒 | 3 | 3 | 3 | 2 | 2 | 均留空 |

**金额复核**。原图与裁剪两种尺度的金额 9/9 一致。对三张原图中每行右侧的金额区域按字符切分，在本机打乱订单顺序，按识别结果对字符分组后逐字目视复核。43 个字符中有 26 个数字、9 个货币符号及 8 个小数点，均与图形相符。将金额重新按整数分计算，9/9 笔均与识别接口返回值一致。本次样本中显示金额的核对通过率为 100%，未核验实际支付流水。复核仅使用原图局部，未将原图、完整金额或可识别的订单内容纳入证据包。

**其他字段**。统一字符全半角和空格后店名两种尺度 9/9 一致。第二张图中一笔在裁剪图有菜名候选，在原尺寸下留空。部分列表只展示商品缩略图和截断文字。系统仅在核对页显示可用片段，结算时保留用户确认的字段。店名和菜名尚无独立真值，以上只能表示候选覆盖率与多尺度一致性。样本未达到外部识别要求的每类至少 10 张，不能据此推断其他订单的识别准确率或节省的时间。

## 接口、同意与回退

1. [安卓选图与预览](../../app/src/main/java/cn/campusbites/OrderScan.kt)只读取本次授权的图，预览裁剪前后都不持久化。用户明确同意才按当前范围重编码。原图输入最多 16 MiB，重编码上限 1,400,000 字节。建议用户先在系统相册处理覆盖在商品区域的隐私字段。
2. [识别接口](../../server/order_import.py)为 POST `/v2/order-import`，使用本人会话，schema version=1，kind=order_import，platform=meituan，consent=true，jpeg 为 Base64。响应 items 每笔含 name、location、priceCents、day、period、hint、confidence、sourceKey、duplicate、similar。未知金额为 null，无法确认日期和餐次为空。推定餐次可改。每次最多返回 12 笔。饿了么 eleme 和京东 jd 保留适配器，当前不在用户界面列出。
3. 服务端依赖独立本机 RapidOCR 进程。未指定 CB_ORDER_PYTHON 时关闭。认证失效 401，拒传 403，字段或图片无效 400，无已完成订单 422，并发忙 429 且返回 Retry-After，工作进程异常 502，关闭 503，处理超时 504。一次最多执行一个任务，进程超时 20 秒，客户端读超时 26 秒，不自动重传。用户可调整、重试或手录。
4. 仅确认后调用 [订单账本](../../server/ledger.py) POST `/v2/me/orders`，使用 requestId、base 和 data。data 包含 kind、platform、version、confirmed=true 和经过核对的 items。每笔含 name、location、day、period、priceCents、sourceKey 和 allowSimilar。服务按用户检查裁剪文件与行号的摘要，同一申请支持幂等重放。同店同金额日期相同或缺失时提示核查，允许用户明确保留为另一笔。不同裁剪的同单无法仅靠摘要确定。删除和撤销沿用原账本，不写公共菜单、评价或已吃记录。

### 同店订单复查

改裁同一截图可能同时改变文件摘要、括号全半角与店名空格。测试先复现“南门 小店(分店)”与“南门小店（分店）”未被提示复核。服务端现对店名统一全半角、大小写和空白，只用于相似提示。原始店名仍分别保存。同店同价且日期相同或缺失时，识别结果标为可能相似，未明确选择“确认是另一笔”时提交返回 409，确认后两笔都保留。已验证不同分店、差一分、金额未知、店名缺失或日期明确不同均不会据此提示。同图同位置的完全重复仍禁止再次导入。

## 隔离演示数据

[演示人员与活动](../../tools/demo_people.py)只在新建临时 demo 库生效，固定与历史库不增加这些数据。三个可登录角色分别有清淡、家常、浓味偏好，口令从仓库外的 CB_DEMO_ACCOUNTS 文件加载。未指定时随机生成临时口令。其余 61 个角色只用于分散虚构活动，没有分发密码。模拟数据不得用作实际用户行为、真实商家口碑或供给核实依据。

| 核查 | 实测 |
| --- | --- |
| 店铺和菜品两类评分 | 84 家店铺共 546 条，256 道菜共 1,648 条。各目标均达到 5 人阈值，使用正常评价接口 |
| 私人记录 | 24 笔订单，49 餐记录，37 条推荐历史，3 项收藏。三个登录角色的订单编号互不重叠 |
| 授权热度 | 117 条窗口浏览，37 条当日自愿确认就餐。两个校区分别验证 |
| 推荐边界 | 默认前三为牛肉炒河粉、清汤抄手、西红柿炒蛋。清淡预算分别为 9.49、9.50、9.51 元时可选数为 0、1、1 |
| 隔离清理 | 退出后临时数据库销毁。fixed、history 不含预置学生，外键检查无异常 |

## 复现

从仓库根目录执行。识别依赖安装到单独的 Python 3.13 虚拟环境。本次使用 Windows 和系统微软雅黑字体。设备、证书、当前调试包要求见 [隔离演示](../delivery/demo.md)。需使用全新输出目录，保证端口 5584 未占用。脚本生成三笔虚构订单图并通过系统图片选择器完成操作。不要把真实截图放进模拟器，也不要提交私有输出。

~~~powershell
$work = Join-Path $env:TEMP ("cb-ocr-" + [guid]::NewGuid())
python -m venv "$work/venv"
$env:CB_ORDER_PYTHON = "$work/venv/Scripts/python.exe"
& $env:CB_ORDER_PYTHON -m pip install --only-binary=:all: -r server/order-ocr-requirements.txt
python -m unittest discover -s server -p test_order_import.py -v
python -m unittest discover -s tools -p "test_demo*.py" -v
.\gradlew.bat --offline assembleDebug testDebugUnitTest --tests '*OrderScanTest'
python tools/audit_ocr.py "$work/actual"
~~~

只有获准的本机资料才可单独执行 `& $env:CB_ORDER_PYTHON tools/check_order_samples.py $approvedFolder`。该参数指定只含已获授权 JPG 的文件夹，不递归子目录。输出匿名汇总。本次 recheck.json 的 SHA-256 为 `864716a31c24ad5be5a85d2c7c3d6c0953ff4f3b85e5b232cfc200e16b53f967`。

## 交付包复验

f7095b18 的 ocr-final/result.json 为 PASS。独立模拟器实际发出 18 个请求，含两次识别。先取消选图与裁剪，后导入三笔，复扫没有多记，删除后两笔、吃过零餐。ocr-final/screens/orders-review.png、orders-duplicate.png、orders-deleted.png 分别展示三种状态。仅使用生成的测试 JPEG。
