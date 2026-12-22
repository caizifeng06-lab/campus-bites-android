# US01 隔离选餐演示与复验

对应 [#1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1)、[#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52)、[#53](https://github.com/caizifeng06-lab/campus-bites-android/issues/53) 和 [#54](https://github.com/caizifeng06-lab/campus-bites-android/issues/54)。

## 给学生演示

按[本机环境准备](../050/review.md)配置 Android SDK、JDK、Python、OpenSSL 和完整 Git 历史。在工作树根目录运行下列命令。保持命令窗口打开，结束时按回车关闭本次临时设备和服务。

~~~powershell
.\RunDemo.cmd
~~~

入口只使用新建的 API 35 模拟器和本机临时 HTTPS 服务。若专用端口已占用，启动会中止。启动器优先选择提交、源码摘要、APK 摘要和开发证书均匹配的 S5 候选，否则离线构建当前调试包，并打印类别与摘要。调试包信任的证书应与本次服务一致。登录时只用虚构的临时账号，退出模拟器后不保留演示数据库。不要把录像、未脱敏截图、原始日志和临时凭据上传到仓库。

1. 先用游客进入选餐。时钟固定在北京时间 2026 年 12 月 21 日午餐。校内店名带“·演示”，窗口、价格、配料声明和营业状态均为合成数据。菜图为有署名的同款参考。
2. 粤海、默认预算 15 元、无偏好的初始样本中，前三个结果为牛肉炒河粉 9 元、清汤抄手 9.50 元、西红柿炒蛋 10 元。检查实装的图片、价格、理由和商家，再看换一道是否保留本餐条件。排序规则有变更时以现场请求和服务端贡献明细复核。
3. 在南区二楼餐厅·演示找牛肉炒河粉。03 面档单份有图，同档大份和 08 烧味单份没有授权图，应分别显示。煲仔饭暂停供应，鲜虾云吞待核实，二者均不应成为当餐推荐。
4. 在本次运行内注册新号、设置口味、退出再登录，比较游客、新号、回访者的排名。核对有花生限制时没有宫保鸡丁，未明确排除花生的菜也应被过滤。用低于所有报价的预算检查无解状态。

5. 在发现页切换到周边商家。粤海 44 家、116 条参考菜单，丽湖 36 家、104 条。按店名搜索，进店查看来源，试用“外卖线索”和“只看有图”，再清空条件切回校内。周边共 40 条记录有同款参考图，17 条有外卖线索。历史记录均待核实，不能据此断言今天有售、价格有效或能配送到校。未授权和未匹配的图片不展示。周边不参加当餐推荐。

## 三份输入分别复验

下表按初始种子统计。可展示绑定来自服务端的有效署名与许可检查，实际首屏可见与解码数量需要打开 APK 复核。旧的 545 条包含 7 条隔离示意和 422 条缺图。固定回归保留这 545 条，并增加原七菜。

| 模式 | 目录记录 | 独立参考图 / 绑定 | 两校区午餐有图 / 供应 | 粤海游客 15 元有图 / 合规 |
| --- | ---: | ---: | ---: | ---: |
| demo | 256（校内 36、周边 220） | 54 / 59 | 16 / 30 | 13 / 23 |
| fixed | 552 | 90 / 116 | 0 / 7 | 0 / 5 |
| history | 545 | 90 / 116 | 无样本 | 无样本 |

演示库覆盖两校区、四家餐厅。南区二楼餐厅·演示有三个午餐窗口、24 个可选规格。服务端另有前一日午餐及当日早、晚餐的核实记录，均按对应的时钟走提交和异人复核。可在脚本中设置 clock.return_value 为 NOON 减 86400 秒、减 14400 秒、加 21600 秒，分别复查昨日午餐、今日早餐、今日晚餐。改时钟后重新取服务日期、餐次和版本。真实试点窗口、实地核价及照片覆盖率仍为 FIELD_PENDING。

~~~powershell
python tools/test_demo_catalog.py -v
python tools/demo_catalog.py --catalog demo --details
python tools/demo_catalog.py --catalog fixed
python tools/demo_catalog.py --catalog history
.\RunDemo.cmd --smoke --catalog demo
.\RunDemo.cmd --smoke --catalog fixed
.\RunDemo.cmd --smoke --catalog history
~~~

目录工具不接受外部数据库、服务地址或密钥参数。每次生成独立临时库。完整明细含供给编号、餐次、名称、窗口、规格、当前价、证据时间和公开署名。可省略 --details 只查看覆盖统计。零分母时 servingCoverage 返回 null。rendered 也保留为 null，待人工按首屏原图核对。

每次 --smoke 可用 --evidence 指定工作树外未创建的目录，默认新建临时目录并打印位置。检查 tests/launch.json 中 APK 摘要、数据范围与按名次排列的媒体 HTTP 状态，再对照 tests/launch-device.json、screens/ 原始 PNG 与 video/ 分段录像。主屏为 1440×3200、560 dpi、字号 1.0，录像为 720×1600。检查首图及首个备选的请求、署名和原始画面是否相符。首屏截图与滚动后的截图分开统计，手工记录可见数、实际显示数、错配数及失败数。入口冒烟不覆盖正式验收轮次。

## US10 选餐、回看与试点

在仓库外指定新的私有证据目录。先检查硬件加速，再逐条串行操作，等待前一组设备关闭后再开下一组。下面的启动检查会在缺少合格候选时构建调试包。旅程与启动检查必须使用同一开发证书和调试包。

~~~powershell
python tools/review.py --check
python tools/review.py --smoke --catalog demo --evidence "$rounds/launch"
python tools/pilot_journey.py "$rounds/pilot"
python tools/test_pilot_journey.py -v
python tools/test_demo_catalog.py -v
~~~

打开 tests/pilot.json。先看 status 和 stage，再查实测请求宽度、首屏几何、选定与记餐点击、游客写入数、恢复后的原餐及下一道菜。对照 screens 和 video。记录截图里的文字与实际图片，HTTP 请求成功不代表图片已渲染。见[现场演练与空表](field.md)及[开发复测](../reviews/development-pilot.md)。

## 接入真实 APK 旅程

[client_lab.sandbox](../../tools/client_lab.py) 默认仍使用 fixed。调用前按验收构建脚本生成同一张开发证书并构建本次 APK。在新建的隔离设备中安装，调用 sandbox(ids, catalog="demo") 后才启动应用。上下文返回临时数据库路径、回环地址、故障注入代理和时钟。多账号联调时让两台临时设备共享同一个上下文。不要在同一进程并发修改测试时钟。

[演示种子](../../tools/demo_catalog.py)仅在工具端创建。沿用[旧图迁移规则](../050/media.md)，先把固定历史快照迁入单独的参考库，再只读校验原供给的校区、店、窗口、名称、规格与指定的素材编号。历史未写规格的单品仅按单份处理。每个演示条目单独指定参考图，演示窗口不代表真实档口。源证据不唯一、缺少署名或素材不符会中止导入。不从关键词猜图，同名、大份、换窗均不会自动复用图片。原图摘要、作者、来源和许可保留，演示库的每次图片绑定可查历史供给编号。牛肉炒河粉、清汤抄手、西红柿炒蛋的首图已补入[同一作品的高清尺寸及署名](../../tools/demo-media/README.md)，保留原缩略尺寸，其他旧图原生宽度 450 或 500 像素。用 launch.json 中 servedWidthsByRank 区分终端实际请求和服务器可用尺寸。餐厅验证与真实图片补拍需另行留证。
