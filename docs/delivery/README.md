# 食间 0.6.0 开发与复验证据

P0 已记录 0 轮 · P1 已记录 0 轮 · P2 已记录 0 轮

这里记录分支开发进展。已实现、单测通过、真机或模拟器实测和正式验收分别记录。历史 0.5.0 的结果只作对照。各批次所列提交为功能修订，实测包摘要以对应复核记录为准。

[逐项索引与执行命令](trace.md) · [128 项条件](trace.csv) · [课程验收表](../course/forms/逐项验收.csv) · [轮次](../course/forms/分级迭代.csv) · [隔离演示](demo.md) · [接口变更](api.md) · [跨端交接](web-api.md) · [逐项接口验收](web-api.csv) · [课程稿同步](课程稿同步.md)

实地核价与真人部分保留 FIELD_PENDING。暂缓的外部调用保留 DEFERRED_EXTERNAL。生产未发布，管理网页由独立协作者开发。

## D06　当餐状态与配料证据

2026-12-22 · f8ae721 · US01、US05 · [#1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1)、[#3](https://github.com/caizifeng06-lab/campus-bites-android/issues/3)、[#5](https://github.com/caizifeng06-lab/campus-bites-android/issues/5)、[#47](https://github.com/caizifeng06-lab/campus-bites-android/issues/47)、[#58](https://github.com/caizifeng06-lab/campus-bites-android/issues/58)

申请售罄须同校异人审核。价格改动与配料证据分开，支持不提交、清空和重新核实。Android 表单见 fe6c13f。

初次 6 项接口反例失败，补至 12 项。开发树复跑 155 项服务测试通过。Android 42 项通过后，追加审核展示测试，专项 5 项通过。

US01-03 公开售罄后不允许旧快照记餐，重新供应要核实价格。
US05-02 只改价不延长配料有效期，证据未知不能视作安全。
US05-03 10.01 元改到 11.09 元后旧账保留 1001 分，供给、规格和图片未变。

手机端新增表单须实装复测。浏览器同库 10 元到 11 元联调属于 US31。

[详细记录与证据位置](../../docs/reviews/development-supply.md)

## D05　按店发现与返回

2026-12-22 · 47c444a · US28 · [#1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1)、[#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52)、[#54](https://github.com/caizifeng06-lab/campus-bites-android/issues/54)

按稳定门店聚合再分页。店内按窗口展示，保留搜索条件与列表位置。

目录服务 7 项和 Android 4 项测试通过。stores01 记录 4 次点击与 2 次返回，固定菜单另测筛选、比较、撤图、改价。

US28-01 南区二楼餐厅实见本餐 24 道，符合条件 19 道。
US28-02 03 面档可见 9 元牛肉炒河粉，有图和缺图项共存。
US28-03 从搜索结果直达详情，返回保留“牛肉炒河”。
US28-04 同名异店与超大门店已做隔离服务测试。

店分与菜分仍待接入。过期、停业和滚动位置还须累计复验。

[详细记录与证据位置](../../docs/reviews/development-stores.md)

## D04　选餐首屏与尺寸

2026-12-22 · 6b88203 · US29 · [#51](https://github.com/caizifeng06-lab/campus-bites-android/issues/51)、[#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52)、[#55](https://github.com/caizifeng06-lab/campus-bites-android/issues/55)、[#56](https://github.com/caizifeng06-lab/campus-bites-android/issues/56)

宽幅主图与价格、窗口、核实时间并列呈现，露出直接选定和换一道。暖白背景，次要操作减色。候选版本改为 0.6.0（6）。

前一构建 33 项 Android 单测通过。layout02 主设备与 catalog02 同菜单对照。6b88203 另行干净构建，主屏原始截图测量主图占内容区 24.8%。

牛肉炒河粉 9 元，03 面档，比默认预算少 6 元。主图从 88 dp 缩略图增至约 208 dp 高，默认字号下直接选定可见。

五种屏幕与三档字号交叉复验中。推荐名次依据需另测，后级功能尚未开始。

[详细记录与证据位置](../../docs/reviews/development-home.md)

## D03　当餐供给、授权图片与独立演示

2026-12-22 · 111a740 · US01、US30 · [#1](https://github.com/caizifeng06-lab/campus-bites-android/issues/1)、[#45](https://github.com/caizifeng06-lab/campus-bites-android/issues/45)、[#52](https://github.com/caizifeng06-lab/campus-bites-android/issues/52)、[#53](https://github.com/caizifeng06-lab/campus-bites-android/issues/53)、[#54](https://github.com/caizifeng06-lab/campus-bites-android/issues/54)

校验核实凭据、窗口与报价。支持本人授权投稿、缩略图审核、错图举报和撤回。固定七菜、合成演示和历史资料分库。

服务端 131 项、演示工具 6 项通过。catalog02 中游客实机完成 4 次点按、4 次滑动、2 次返回，3 次公开图片成功响应、0 次私人写入。

30 道合成午餐中 16 道有授权图，默认 15 元可选 23 道中 13 道有图。详情可查参考图、供给来源和有效期。取消照片登录后回到原菜。

原参考图仅 450 或 500 像素。需双端复验投稿、审核、失效与撤权。实地核价 FIELD_PENDING。

[详细记录与证据位置](../../docs/reviews/development-catalog.md)

## D02　注册、建档与返回目标

2026-12-22 · 6d9926b · US27、US06 · [#6](https://github.com/caizifeng06-lab/campus-bites-android/issues/6)、[#9](https://github.com/caizifeng06-lab/campus-bites-android/issues/9)、[#55](https://github.com/caizifeng06-lab/campus-bites-android/issues/55)

注册后显示可跳过口味卡。少吃辣只影响排序，完全不吃辣与本餐限制合并。登录或注册完成后保留原操作目标并重新校验。

Android 26 项、服务端 122 项通过。API 35 主设备 auth01 两段录屏、四张原图。

粤海、15 元、香辣的新号首选 12 元宫保鸡丁饭。另一个新号从我的注册，跳过后回到我的，未自动写收藏。

跨账号草稿隔离与失效恢复仍要在最终设备复验。

[详细记录与证据位置](../../docs/reviews/development-identity.md)

## D01　云端版本与恢复

2026-12-22 · a418d11 · US32 · [#34](https://github.com/caizifeng06-lab/campus-bites-android/issues/34)、[#39](https://github.com/caizifeng06-lab/campus-bites-android/issues/39)、[#47](https://github.com/caizifeng06-lab/campus-bites-android/issues/47)

目录与媒体版本不能倒退，配置按校区比较，登录态结束时清空内存。旧库恢复查最高修订的所有回执，同版本删除优先，残缺迁移不开放读取。

原客户端两条新断言失败，修复后 22 项单测通过。服务端迁移 10 项、账本 8 项，完整 117 项通过。

合成恢复同版删除与写入的两种顺序均保留删除。丽湖 v2 与粤海 v1 的个人资源及回执按现行校区返回。

需在同一最终构建复验沙箱、升级回退和双设备切换。

[详细记录与证据位置](../../docs/reviews/development-cloud.md)
