# P0 US10 演示入口与现场演练

- 关联任务：#10 #1 #52 #53 #54 #56
- 用户任务：在虚构午餐中先以游客按预算和忌口选菜，再登录选定、撤销记餐、重新选餐、进店看图。冷启动重登后应能在云端找到原来的一餐。
- 保留与风险：七道固定回归菜、36 条多店演示与 545 条历史参考分别建库。示意和参考不冒充实拍。无图菜仍可选。真人与现场核价一律 FIELD_PENDING。
- 工程证据：activation10.log 确认 WHPX 可用。hero-photo-red.log 首图只有 500 像素，hero-width-red.log 未区分主图和列表请求。hero-width-green.log 八项通过，hd-layout_journey.log 八项、hd-pilot_journey.log 两项、hd-field_rehearsal.log 九项通过。试点演练故意注入短理由价差错误，首次未拦截，现逐项核对并在首次硬违规停止。
- 前后对照：launch10/tests/launch.json 和 launch10b/tests/launch.json 使用相同 APK 和菜单。原宽 500 的首选改用同一授权照片的 1920 版本，备选 500、500。三项均 HTTP 200。三张高清规格不多算三件作品，窗口和规格不同的炒河粉不继承。
- 设计与实装：按 3 号稿选餐目标核对 launch10b/screens/launch-guest-first.png 和 pilot01/screens/pilot-cold-first.png。实装 1440×3200、560 dpi、字号 1.0，主图 1314×731，占可用高度 24.8%。选定热区高 50 dp。无需滚动可看价格、商家、理由和选择。首个备选仅上部露出，向上滑动后看完整价格与署名。
- 图片与演示：两次独立启动均用临时 HTTPS 服务和新设备。首屏可见候选含局部两项，实际渲染两项，首图与抄手符合菜名，无错配和加载失败。历史 90 图、116 绑定、422 缺图、7 示意隔离，0 当餐合规，比例无样本。演示 19 图、19 绑定、17 缺图，午餐有图 16/30，默认粤海合规 13/23。现场无数据。见 launch10b/tests/launch.json 和 tools/demo-media/README.md。
- 推荐与反馈：pilot01/tests/pilot.json 一次选定、一次记餐，撤销后账本为空，重记后因近期吃过改推清汤抄手。8 元清淡不辣避花生无解，预算试调至 10 元后可撤销。混排时三丝汤面有价格和选餐入口，详情标明暂无可用图片。重登读回原餐 9 元。
- 实测范围：pilot01 原始 32 张 PNG、6 段 MP4，APK SHA256 为 f4a7b53a5c16108790aa1c38edcc999ca410ff11b14904ade783646da3690ceb。pilot-return-cloud.png 记录列表有缩略图，pilot-return-same-meal.png 详情缺图，已登记 #52，待改后复验。
- 高清包复演：pilot02/tests/pilot.json 同一安装包两次单击选菜与单击记餐，中途撤销一次，最终云端一餐，游客写入零。24 次媒体请求均成功。pilot02/screens/pilot-cold-first.png 主图为 1920 版本，两个备选实际请求宽度均为 500。pilot-conditions-adjusted.png 中预算试调后仍显示清淡、不辣和花生限制。pilot-receipt-receipt.png 及 pilot-return-cloud.png 的原餐、价格和图一致。另存原始 32 张 PNG 与 6 段 MP4，审看范围限隔离开发。
- 现场演练：field02.json 的模拟菜单为三窗口 24 道，准确授权参考图 13/24，距 80% 少 7 条。8 个合成角色交叉执行两种方法，各合规 6/8，预设应用组无提示合规并能复述为 4/8，硬条件违规为零。仅校验分母、故障和停试逻辑。五张现场记录表均保留空白，参见 ../delivery/field.md。
- 留存风险：正式验收轮次尚未开始。与实地核价、试用、外部联调和上线分开。
- 工程结论：通过
- 体验结论：需改进
- 真人试点：未验证
- 正式上线：未验证
