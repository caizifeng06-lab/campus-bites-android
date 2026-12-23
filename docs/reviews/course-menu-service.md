# 课程菜单的服务端复核

- 关联任务：#50、#53、#55
- 用户任务：学生在粤海用 15 元找清淡午餐，能得到符合预算的候选并打开详情。
- 保留与风险：课程客户端通过查询参数 cbMenu=course-v1 启用课程菜单，普通请求、已有维护结论及显式忌口保留。课程菜单按请求计算，学生主动保存的记餐仍属于该账号。
- 工程证据：python -B -m unittest discover -s server -v 通过 419 项。course-red.err 留存旧版失败，course-green.err 覆盖 server/test_course_menu.py 三项回归，course-suite.log 为初版全量结果。公网初测 course-live1/production-answer.png 仍为空，网关只转发指定请求头。改用查询参数后，course-gateway-red.log 的失败用例已修复，course-gateway-green.log 四项通过，新增重复与错误参数校验。course-live2/compare.png 发现规格为空，course-spec-red.log 复现。课程报价缺少规格时以单份计价，course-spec-green.log 五项通过，原规格不写回。
- 前后对照：旧版粤海清淡午餐为空。新版本两校区四个餐次均有候选，949 分排除清汤抄手，950 和 951 分接受，普通请求仍为空。
- 设计与实装：未更改页面布局。验证服务端选餐、店铺、详情与 AI 工具对同一菜单的读取，手机实测另记。
- 图片与演示：沿用目录中的图像授权及菜品对应关系。参考价格不创建核价记录，verifiedAt 保留为零。
- 推荐与反馈：隔离库中验证 AI 工具与手选候选一致，确认价格相同，重放不重复记餐，未知过敏原不能绕过忌口。
- 留存风险：本次仅为课程客户端补齐当天尚未维护的校内餐品，实地供应与价格未核验。部署通过受控发布工具，回退用 campus-api rollback。
- 工程结论：通过
- 体验结论：未验证
- 真人试点：未验证
- 正式上线：未验证
