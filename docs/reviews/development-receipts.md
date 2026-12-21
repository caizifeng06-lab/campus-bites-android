# P0 US08 一次确认与个人回执

- 关联任务：#8 #4 #5 #9 #12 #39 #51 #55
- 用户任务：已选午餐后点一次记账。当场核对原价与餐次，能撤销或稍后补充体验。游客取消不写账，重试不记两次。
- 保留与风险：保留手填或主动粘贴后的预览、独立反馈、收藏、避雷。迟到结果不能让另一餐被撤销。已选菜失效或售罄时不得按新价静默记账。
- 工程证据：quick-red.log 的 ordinaryRecordIsVisibleBeforeOptionalFeedback 先失败，quick-green.log 构建成功。python -m unittest discover -s server -v 共 182 项通过，独立 test_quick_receipt.py 8 项通过。tools/test_receipt_journey.py 7 项通过。stale-choice-red.log 复现改价无解释，补充非前三独立确认与到期边界，stale-choice-green.log 中 Android 53 项和 Lint 通过。
- 前后对照：原先已选仍需进入表单、预览再确认。receipt01/tests/receipts.json 记录一次点击、一个写请求、重启后只读回一餐。双击只记一餐。写后断流查回执为 200，不再写入。断网恢复查 404 后同号写一次；会话过期返回 401，原账不变。
- 设计与实装：对照 02 与单屏选定态，receipt01/screens/receipt-normal-selected.png 的确认按钮在首屏，撤销与反馈见 receipt-normal-saved.png，价格、窗口与规格同屏。回执淡色账单和顶部成功提示有重复，待继续精简。原始文件限本地，APK SHA256 为 7305f354f99750477b922ecbe9652a0bb55d59ec4d046825374eb60fcfe02623。此次实装早于旧选择刷新修复。
- 图片与演示：tools/receipt_journey.py 启动独立 1440×3200、560 dpi、字号 1.0 的 Android 35，临时 HTTPS 固定合成菜单，29 张 PNG、10 段录像。无图主菜以品类代替，混排与撤图见 development-media-return.md。
- 推荐与反馈：普通记餐不调用试算和下一餐推荐。补充喜欢先核对后保存，再撤销恢复原单。历史复制到粘贴须主动点击，预览、取消删除、确认删除与撤销见 receipt-paste 系列。个人试算入口另由 US04 检查。
- 留存风险：新包须复测选中后异人售罄、已选非前三取消与断网状态。旧版 25 项与完整分级验收未签收。
- 工程结论：通过
- 体验结论：需改进
- 真人试点：未验证
- 正式上线：未验证

## 迟到的回执

receipt-floor-red.log 中服务已推进到 3，本地读回 2，旧代码仍可能把 1 的回执视作可展示的旧记录。补充严格版本与资源类型检查，拒绝小数、字符串和落后的本人快照，保留原号供再次核对。receipt-floor-green.log 的 Android 54 项与 Lint 通过。设备上的多端故障组合仍须复验。
