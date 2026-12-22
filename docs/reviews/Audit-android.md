# 整改实装复核 · 从一句话到本餐决定

- 关联任务：#2、#7、#9、#11、#14、#15、#19、#20、#38、#50–56，独立产品审计 4e3e628。
- 用户任务：游客只剩 9.50 元，想吃清淡的。先比两道，再说一句话缩小选择。如果不想重复昨天那一餐，在当前位置登录继续。
- 保留与风险：保留供给与配料约束、同窗口替换、选择与已吃分离、收藏和原有字体。开发信息退出消费界面，保留缺价、来源、权限和食品信息不全的必要提醒。
- 工程证据：red2.log、all1.log 记录精度、备选短理由与解释折叠问题。pilot2.log 记录同意前重绘崩溃，red2Midnight.log 记录跨天回填未提醒。all4.log 构建与 lint 成功，45 份 JUnit 报告共 235 项，失败和跳过均为零。server3.log 371 项、tool2.log 396 项通过。
- 前后对照：原 38round.png 和 39none.png 显示预算被降为 9 元。final/screens/fen-result.png 显示 9.50 元上限和清汤抄手，low-offer.png 明确差价仅 0.01 元并等待确认。
- 设计与实装：A.png 为纵向紧凑主图与完整备选，B.png 为双列备选。作者暂取 A，未经用户选定。final/screens/fen-first.png 在 1440×3200、560 dpi、字号 1.0 同屏显示首选及备选的图、名称、档口、理由、价格和比较入口。保留原字号，收起次要信息。
- 图片与演示：final/screens/demo-home.png 可见牛肉炒河粉、清汤抄手的同款参考图。demo-nearby.png 可见店铺及参考菜单。demo-fresh.png 的鱼片粥没有核准图，只用类别图标。没有因照片改变排名。原始订单照片未纳入公开资料。
- 推荐与反馈：final/screens/fen-why.png 标明唯一候选及预算依据。intelligence-applied.png 保留花生忌口。移除排序因素对照及反馈撤销的服务验证见 Audit-ranking.md。
- 留存风险：固定目录和演示目录分开，全部使用一次性会话与隔离库。没有真实学生满意度、真实成交价或持续学习的长期证据。测试用语和视频只保留在仓库外。
- 工程结论：通过
- 体验结论：已审阅
- 真人试点：未验证
- 正式上线：未验证

## 重现与判定

| 入口 | 判据 | 复测结果与私有画面文件名 |
| --- | --- | --- |
| 口语、手选 | 949、950、951 分同一菜单，显式确认才改变预算 | low-offer.png、fen-result.png、high-result.png 和 manual-result.png。950 分有清汤抄手，951 分余 1 分，949 分先停在差额建议。 |
| 游客说原始例句 | 有就地登录和本次不排除两个动作，取消不丢句子 | continuation-choice.png、continuation-restored.png、continuation-resumed.png。登录后按账号昨日记录排除清汤抄手，仍为 20 元和清淡。跨日要求重新确认的证据为 SpokenDialogTest。 |
| 每日菜单 | 点击生成后无需再滚动，看清缺哪餐，能保存并复核 | plans-draft.png、plans-saved.png、plans-checked.png。固定目录安排午餐番茄滑蛋饭 10 元，早晚餐明确缺供应。 |
| 收藏、分享 | 输入应用生成的全文，混合不同目标应拒绝 | share-favorite.png、share-conflict.png、share-received.png。撤回后的 share-rejected.png 没有无效的重试按钮，share-retained.png 仍可改个人副本。 |
| 手机与审核台 | 学生提交，审核人同库复核，旧餐历史稳定 | cross-ten.png、web-diff.png、web-updated.png、cross-eleven.png、cross-frozen.png。学生看到 11 元，已记一餐仍为 10 元。 |
| 文本助理 | 取消时零调用，重开并同意后一次，硬条件保留 | intelligence-consent.png、intelligence-draft.png、intelligence-applied.png。仅模型返回替换为受控响应。 |

前述 final/ 设备记录对应过渡包 a03c31e265c9b677a76a4ef5edf6b134fa30570365d70b2fba5c3b1550d7c6f6。后续客户端仅变更了口语登录跨天恢复与共同房间重新核对，复测见本次交付索引。上述窗口测试的设计依据为原选题稿“找菜与决策”、完整产品方案、docs/next/04 原始需求及逐项验收表。冻结原件不修改。
