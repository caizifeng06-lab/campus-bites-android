# 食间 0.6.0 课程客户端与正式 AI 联调

- 关联任务：#50、#53、#55
- 用户任务：在粤海校区询问“午餐预算15元，想吃清淡一点，今天有什么推荐？”，直接看到有价格、地点和操作入口的菜品，并比较前两道。
- 保留与风险：保持正式账号、DeepSeek 和服务地址。只给启用 courseMenu 的安装包添加菜单参数。演示价按分计算，缺规格按单份计价。资料不构成忌口安全证明。
- 工程证据：course-v3-suite.log 服务端 421 项通过，course-v4-android.log 运行 gradlew.bat --offline -PcourseMenu=true assembleRelease testDebugUnitTest，安卓 307 项通过。course-v3-public.log 确认粤海与丽湖早午晚和夜宵均有 15 元清淡候选，午餐分别为 13、5 项。粤海 949 分无结果，950 和 951 分能选到清汤抄手。
- 前后对照：production-1420/production-answer.png 原为零结果。course-live1/production-answer.png 表明网关丢弃了最初的自定义请求头。改用 cbMenu=course-v1 后 course-live3/production-answer.png 已能正常推荐。普通请求保留原结果。
- 设计与实装：保留原页面布局。course-live2/compare.png 因缺规格不显示差价，course-live3/compare.png 显示差价但窗口信息不足。course-live4/compare.png 改用已知的餐厅信息。设备 1440×3200，560 dpi，系统字号 1.0。
- 图片与演示：course-live4/home.png、course-live4/production-answer.png、course-live4/more.png 为正式服务器上的体验账号登录后，点底栏 AI 选餐、输入原句、点发送并确认的结果。本次返回清汤抄手 9.50 元、番茄鸡蛋粿条 10.50 元、白菜猪肉水饺 11 元。缺图不套用其他菜品照片。
- 推荐与反馈：course-live4/returned.png 从比较页返回保留推荐。用隔离库核对保存与重放，正式账号未新增记餐、评价或反馈。
- 留存风险：演示须联网并使用学生账号。AI 每个服务进程设置 30 次调用上限，一轮对话可能消耗多次调用。课程客户端主动记餐会写入当前账号。未做商店发布、真人试点或现场核价。
- 工程结论：通过
- 体验结论：已审阅
- 真人试点：未验证
- 正式上线：已验证
- 上线证据：course-v3-deploy.log 对应服务端 c3381f5b915b36daee9c4264e73b460a4f324d83。发布前已备份，学生及控制台启动检查均为 200。如需回到前一版，使用 campus-api rollback。安卓只在演示模拟器安装，release 构建由本机调试证书签名，APK SHA-256 为 650E7926829BE51C0A89CA73E768FC6AA1A218CA32678E643FE8D9A926BA2DC0。以上日志与截图在本机“食间-方案A实施证据/特色对接”目录。
