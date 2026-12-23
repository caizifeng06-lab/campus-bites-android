# 方案 A · 记餐与反馈归因专项

- 关联任务：#4、#8、#50、#55、#56，US02、04、06、08。P0 开发专项，不计分级轮次。
- 用户任务：学生刚选完午餐，觉得太油。确认前看懂仅记餐与以后少油的差别，保存后直接在“我的”找回来源，能单独撤回调整。
- 保留与风险：保留快捷记餐、预算、忌口、同店规格、试算不写入及结束本餐预测。只避此菜是排除。私人感受不发布为公开评价。
- 工程证据：server-full.err 431 项，final-android.log 与 Android单测.json 共 302 项，debug 与 release 构建完成。tool-retake.err 记餐工具 22 与 6 项。effect-red.log、red-control.log 和 trialcheck.err 保留失败。见[接口约定](../../server/feedback-preview.md)与[服务回归](../../server/test_feedback_effect.py)。
- 前后对照：trialold 的 c8384900 把记餐与少油合并解释。08ec3194 分开了三种状态，但保存后进入“我的”三个账号都看不到生效记录。写入后为快速显示回执暂缓推荐计算，个人页读取了空快照。0c764b13 进入该页时按需重读，当秒数相同时用回执核对最近感受。trialfix 三人各自默认预算及 uniform15 三人统一 15 元全部复测，保存与撤回各一次，取消不写。
- 设计与实装：同餐对照.html、来源对照.html，trialold/screens/trial1-estimate.png 对照 trialfix/screens/trial1-estimate.png、trial1-compare.png。折叠态先给净影响，展开核对地点和规格。trialcheck/screens/trial1-failure.png 对照 trialfix/screens/trial1-source.png、trial1-confirm.png、trial1-withdrawn.png。主设备 API 35、1440×3200、560 dpi、1.0。登录后首页至试算 5 次点击，展开再保存共 7 次，含撤回取消、再次确认全程 13 次。
- 图片与演示：临时合成粤海午餐，固定业务日期 2026-12-21。首页与记餐回执见 trialfix/screens/trial1-home.png、trial1-saved.png。此次未改变图片策略，混排、全缺图和授权撤回本专项未验证。
- 推荐与反馈：15 元同菜单清淡首选清汤抄手→三丝汤面→三丝汤面，第二个备选才因少油变动。家常牛肉炒河粉→牛肉炒河粉→清汤抄手。浓味烧鸭套餐→炸酱面→清汤抄手。21 组条件有 7 组首选未变、3 组可见菜名顺序未变。审计脚本对照见 after/04-控制记餐因素.json。手机端试算前后完整账本相同，撤回后该笔恢复仅记录且保留太油。
- 留存风险：按 US08-01 保留选择历史。“就吃这个”单写一次 history 并增加 revision，不写就餐。审计建议的选择零写入按字面未满足。原题双入口、弱网和大字号等完整复验仍待进行。展示详情中重复了菜名。没有将独立服务对照或不同 APK 的结果合并签收。
- 工程结论：通过
- 体验结论：需改进
- 真人试点：未验证
- 正式上线：未验证
