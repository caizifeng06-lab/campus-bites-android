# P0 照片撤回与显示开发检查

- 关联任务：#45 #47 #54
- 用户任务：作者收回图片授权，能确认撤回及原因，另一端不能继续看到旧图。
- 保留与风险：保留原审核意见，不应将其当作最新结果。旧请求不能恢复已撤授权。
- 工程证据：基于独立模拟器与自制测试色卡，labdry/media03/screens/author-withdraw-result.png 显示状态和原因不一致。withdraw-red.log 的新断言失败，withdraw-green.log 的客户端专项和 withdraw-service.log 的 7 个服务端用例复测通过。
- 前后对照：服务原已返回 withdrawal 和 explanation。申请列表原先只取后者，导致“已撤回”下方仍标采纳。现优先显示撤回理由，旧审批另列在详情。
- 设计与实装：测试图与真实店铺实拍分开。核对“我的 → 照片申请”内状态、撤回理由、历史审核意见、返回和刷新。新包实机复测进行中。
- 图片与演示：首轮设备实测从系统选择器进入，未审内容不公开；异人采纳后显示，作者撤回后另一端不再展示，旧 URL 404，旧分页 409。
- 推荐与反馈：不以照片授权作为供给在售证据，不因缺图改变硬条件。
- 留存风险：仍需全新设备的举报、过期、策略关闭及恢复复测。合成色卡仅用来验证选择器与授权，不计真实图片覆盖。
- 工程结论：未验证
- 体验结论：需改进
- 真人试点：未验证
- 正式上线：未验证

## 同一问题的双端复验

1d7207d 对应调试 APK 的 SHA-256 为 c9977db42e4be2d9e05b6ac1f76386c73c8d58d1a743ba8326b2ea1bf18a777b。入口 python tools/media_journey.py，离线工具测试 4 项通过。labdry/media04/tests/media.json 记录游客取消、跨校与本人拒绝、驳回、作者撤回、举报采纳、策略关闭与恢复、授权到期 7 组，另有 59 张原始 PNG、19 段 MP4。分段录像内 81 次点击、14 次滑动、1 次返回。虚构账号输入不计入录像。

- 原图对照为 screens/withdraw-review-inspect-0.png、withdraw-detail-published.png、author-withdraw-result.png、reviewer-refresh-removed.png。审核原图 960×640 及 360×240 缩略图，撤回后作者端优先显示撤回理由，另一端已去图。此包无图详情仍未显示明确的类别占位，新包须再验。
- 举报后的 reader-refresh-removed.png 及策略恢复和到期对照 availability-policy-on.png、availability-expired.png 已核对。应用仅传清理后的图片，原始测试文件带虚构位置。原件、账号和受保护地址均不上传。
