# P0 US09 过期会话与恢复核对

- 关联任务：#9 #39 #8 #45 #56
- 用户任务：记到一半登录过期，同一账号能核对并继续，取消或换账号看不到上次输入。云端恢复不应让删除过的餐再次出现。
- 保留与风险：仅在当前 ViewModel 存放表单输入，不保存到系统状态或设备磁盘。会话失效先清显示，原账号复核通过才重建编辑页。已写入但回执未明时须按原号查证。
- 工程证据：draft-red2.log 中页面重载丢失午餐草稿，draft-green.log 修复后通过。draft-all-green.log 包括 Android 64 项与 Lint。临时库异常恢复曾有非法版本、过期时间、损坏档案、旧删除行混入等反例。verify-recovery-server.log 全套 204 项含账户 14 项通过，verify-recovery-tools.log 5 项通过。详见 [恢复契约](../delivery/account-recovery.md)。
- 前后对照：此前仅保留返回目标与部分选中菜。现在核对本人、个人版本、校区日期餐次、供给、价格及有效期，拒绝使用旧试算。更换用户不继承草稿。临时库异常不再用空记录掩盖。
- 设计与实装：1440×3200、560 dpi、字号 1.0。recovery01/screens/recovery-manual-before-manual.png 与 recovery-manual-after-resume.png 对照 8.75 元小份晚餐，分类、日期、地点未丢失。本人重新确认后 recovery-manual-after-saved.png 只出现一餐。APK SHA256 为 f1828af0912aace1ca45f92276fa49340863789329f1539d595cd27d3e07cac1。
- 图片与演示：手填不展示图片。另在 mealmedia01/tests/meal-media.json 用 5ee9b5e2a7b7 隔离包双机真实投稿合成色卡。注入两次 503，回执原图与列表缩略图分别取回一次。撤回后两地址均 404，旧页 409，注入旧账本后自动重读一次，客户端刷新后旧地址请求为零。原价 1500 分，重登仍一餐。图见 meal-media-reader-receipt.png、meal-media-removed-stale-then-current.png 和 meal-media-restart-unchanged-bill.png。
- 推荐与反馈：恢复表单保留喜欢、太油与仅记录，自动写入零次。本批不改排序参数。过期供给与已删记录不得自动选中。
- 留存风险：混合快照防护依赖保留回执，整库一致回退仍需外部备份记录。旧 25 项及正式分级仍需实装。
- 专项补测：recovery01/tests/recovery.json 的 12 种中断完成。手填、编辑、试算和保存四项均需主动确认。取消、换号、改餐、删餐、售罄和到期六项均无自动写入。保存后读快照或查回执返回 401 时，重登查原号，账上仅一餐。所有场景的第二账号均未变。对照 screens 下 recovery-edit-after-resume.png、recovery-trial-after-explicit-preview.png、recovery-switch-after-empty-form.png、recovery-sold-after-invalid.png、recovery-receipt401-after-uncertain.png 和 recovery-receipt401-after-verified.png，失败时保留核对入口，成功后显示 10 元回执。此为开发包专项，未计正式轮次。
- 工程结论：通过
- 体验结论：未验证
- 真人试点：未验证
- 正式上线：未验证
