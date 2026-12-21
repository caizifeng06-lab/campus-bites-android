# P0 US26 同名不同菜、个人管理和评分重排

- 关联任务：#60 #59 #50 #52 #55 #56
- 用户任务：先核对分店、窗口和规格，再决定是否公开本次打分。可从我的评价回到原菜，改分或撤回。另一个账号能核对分数但看不到个人笔记。
- 保留与风险：店分与菜分独立，历史成交价不变，举报不能压低正常低分。撤回、待审和少量样本不参与排序，忌口与预算优先。
- 工程证据：最初 test_offer_score 七例缺版本、摘要或评分贡献，新增投影使旧快照八例比较失败。改后分别验证公开两类摘要、冻结快照无评分字段及其余全部字段相等。us26-offer-08-suite.log 中 python -m unittest discover -s server -v 共 261 项通过，包含 11 项服务、7 项投影和重排。offer-ui-red.log、offer-revision-red.log、offer-mine-red.log 分别暴露入口、退版和个人列表缺口。offer-ui02.log 中 Android 83 项与 Lint、调试包构建通过。
- 前后对照：同价同名菜原来无独立菜分。server/test_offer_score.py 在固定校区均值 3.5 下五人均分 4.0 和 4.6 的排序贡献分别为 0.12 和 0.19，撤回后四人贡献为零。店分不变。
- 设计与实装：主页、店内和详情分别列菜分与店分。记餐回执保留两个独立入口。offer01/screens/offer-meal-home.png 的首屏可见价格、店、菜分和店分，offer-first-preview.png 只显示主动提交内容。offer-stale-conflict.png 保留 3 星草稿并提示重读，offer-stale-reread.png 读回 5 星。offer-mine-list.png 和 offer-mine-final-withdrawn.png 可区分本人评价与撤回空态。
- 图片与演示：隔离 HTTPS 供给与合成样本，不将示意图、演练价格视作现场结果。缺图不借用同名菜图，见 offer01/screens/offer-guest-1-detail.png。撤图专项见 development-media-return.md。
- 推荐与反馈：服务专项验证历史记餐及审核快照无评分污染、主动勾选才关联自报经历，详见 us26-offer-08-suite.log 和 offer01/tests/offer-reviews.json。推荐变动不改变供给修订，不因他人改分阻止合规记餐。
- 留存风险：请结合 docs/delivery/reviews-api.md 第六节的旧表迁移与回滚演练。本批开发复测不计正式轮次。
- 实装复测：offer01/tests/offer-reviews.json 为 CAPTURED。两台 1440×3200、560 dpi、字号 1.0 隔离设备安装同一 APK，SHA256 为 f4a7b53a5c16108790aa1c38edcc999ca410ff11b14904ade783646da3690ceb。留存 54 张原图和 18 段录像。offer-tools01.log 三项隔离 HTTPS 通过。核对同名四目标、私人反馈、发布、取消、举报驳回、三次重放、跨账号隔离与 409。评分版本 18→19→21→22→23，菜分从四人到五人 4.0、改分 4.6、撤回后四人。店分始终 3.0 分五人。offer-peer-final-detail-return.png 返回详情为四人和 11 元，offer-history-original.png 为原餐 10 元。
- 工程结论：通过
- 体验结论：已审阅
- 真人试点：未验证
- 正式上线：未验证
