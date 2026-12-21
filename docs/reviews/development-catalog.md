# P0 目录与照片开发检查 · 不计正式轮次

- 关联任务：#1 #9 #45 #51 #52 #53 #54
- 用户任务：游客查看有授权的午餐照片、找到窗口与有效期，遇到错图先登录，取消后能回到原菜。
- 保留与风险：固定七菜与 545 条历史资料分开。新增的 36 条合成目录不可进入正式服务。严禁参考照片被理解为本窗口实拍。
- 工程证据：server 131 项、演示模块 6 项通过。见 ../delivery/catalog-server.md、../delivery/demo.md。客户端 SupplyTest 先失败两项。新增授权与供给状态校验后复测通过，投稿审批更新后再跑 PhotoContributionTest、SupplyTest 和 CloudApiTest 通过，见 catalog02-build.log。
- 前后对照：catalog01 游客取消登录后没有看到页顶的详情二字。catalog02 补截取消后的同一位置，实测仍在原菜详情下半页，滚动回顶部后可见原菜名和详情，继续系统返回可回到选餐。测试保留原断言，先查入口再滚动。
- 设计与实装：主设备 catalog02/screens/catalog-first.png、catalog-offer.png、catalog-license.png、catalog-guard.png、catalog-cancel-origin.png。首卡仍只有 88 dp 缩略图，与高清稿差距见 #51。无图、窄屏、大字和实际审核全流程需后续累计复验。
- 图片与演示：python tools/catalog_journey.py 指向新的外部目录。catalog02/tests/catalog.json 记录 3 次公开图片成功响应，0 次私人写入。牛肉炒河粉及备选清汤抄手显示同款参考，详情可查授权。原图仅 450 或 500 像素，不报告原生高清。
- 推荐与反馈：合成午餐 30 项供应，16 项有授权图。粤海游客 15 元上限下 23 项合规、13 项带图。首选 9 元，理由仍为预算内，见 #55。
- 留存风险：签名和跨端累计检查未完成。图片内容和变体需复核员核对。实地供给与真实照片权利不由模拟数据证明。
- 工程结论：未验证
- 体验结论：需改进
- 真人试点：未验证
- 正式上线：未验证
