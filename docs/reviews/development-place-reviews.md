# P0 US25 分店独立评价

- 关联任务：#59 #50 #52 #56
- 用户任务：游客读同名不同店的口碑。登录学生能明确选择公开的星级、标签和短评，不记餐也可写，举报可复核，隐藏后可申诉。
- 保留与风险：不复制私人反馈，不区分用户真实身份。分店均分由可见的独立评价计算。审核、申诉不得由同一人完成。只给低分不能成为隐藏理由。
- 工程证据：place-review-red.log 缺公开入口与审核队列。review-rollback-red.log 拒绝旧评分版本的测试失败，branch-preview-red.log 复现分店编号及确认预览不足。place-ui03.log 的 Android 78 项与 Lint 通过。us25-reviews-16-suite.log 服务全量 243 项通过，含 17 项评价和 10 项目录投影。place-tools02.log 临时 HTTPS 工具 5 项通过。
- 前后对照：原来仅个人反馈。place01/tests/place-reviews.json 中版本 8 至 15，四人、第五人打 2 星、举报仍公开、隐藏、申诉、恢复、改 5 星与撤回依次显示样本少、4.0、4.0、样本少、样本少、4.0、4.6 和样本少。同名分店仍为一人。三次原请求重放均无额外人数，原个人账本不变。
- 设计与实装：按发现列表与店内页尺寸审看，1440×3200、560 dpi、字号 1.0 双机。place01/screens/store-guest-empty-directory.png、store-guest-twin-summary.png、store-guest-summary.png 可见三个样本状态。store-publish-preview.png 中确认时短评变浅，分店标题又完全相同。已补预览卡与分店区分字段，需在新包重看。
- 图片与演示：place01/screens/store-guest-summary.png 用固定午餐与合成同名店。原始 56 张 PNG 和 19 段 MP4 保留在隔离目录，APK SHA256 为 51ebdb681445800ca150b7c4bd344770bb19580be3b66dd634b2afcfaf853bee。此包早于分店短码和版本防倒退补丁。历史店不伪造可售状态。
- 推荐与反馈：默认不关联吃过。store-appeal-hidden.png、store-author-restored-restored.png、store-edit-public.png、store-withdraw-withdrawn.png 记录不同审核人与作者端的结果。无个人资料写入，店分不等于菜分。按菜重排另见 US26。
- 改后复测：cf0afad 对应 place02/tests/place-reviews.json 为 CAPTURED，APK SHA256 为 2262b4ba60c62d10f750a0442569c0a75f24c4738b01a63f29ad58dfa866acf0。双机重装复现全部状态、三次原请求重放与同名分店隔离，账本未变。另存 56 张 PNG 与 19 段 MP4。重看 place02/screens/ 下 store-guest-empty-directory.png、store-guest-empty-summary.png、store-guest-twin-summary.png，按窗口或代表菜和不同短码识别。store-publish-preview.png 深色短评完整。store-peer-edited-edited.png、store-withdraw-withdrawn.png 可区分 4.6 分、撤回后四人样本少。
- 留存风险：累计业务回归与正式分级各自留证。本批为功能开发，未计轮次。
- 工程结论：通过
- 体验结论：已审阅
- 真人试点：未验证
- 正式上线：未验证
