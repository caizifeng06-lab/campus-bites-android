# 口语输入与可选 DeepSeek 辅助

- 关联任务：US20、US02、US09、#20、#2、#55，独立审计的原始例句与 24 条补测。
- 用户任务：学生需要 15 元内、不吃花生且想清淡。允许补充少油偏好，先核对再找菜。取消授权时不发出请求。
- 保留与风险：原有规则离线提取条件。本餐不允许通过模型调整价格、库存、菜名或放宽本机已确认的忌口。只允许已登录的学生主动发本次短句。
- 工程证据：server/test_meal_assistant.py 的 5 项覆盖会话、请求重放、畸形响应、超时、限流与关闭。WSGI 的 429 曾因缺少退避信息触发异常，已先加两条失败路径，再复测状态和退避头。server2.log 服务用例共 369 项通过，包含以上测试。
- 前后对照：原先只有规则识别。新入口默认隐藏，显式配置服务后出现。在 pilot 和 pilot2 实装第一次点击同意前发生重绘空指针，已提取独立确认组件，补了反复取消重进测试。final/intelligence 在隔离响应下通过。
- 设计与实装：原界面主操作仍是本机识别。实测先展示原句和接收方，取消不请求，再次点击并同意才发送。画面索引 final/screens/intelligence-consent.png、final/screens/intelligence-draft.png、final/screens/intelligence-applied.png。
- 图片与演示：final/screens/intelligence-consent.png 为发送前画面。固定目录仅作输入与权限验证。没有向模型发送图片、订单或档案，没有用模拟结果宣称联网成功。
- 推荐与反馈：final/screens/intelligence-applied.png 记录模拟返回仅追加少油，应用后仍显示 15 元、清淡、本餐避花生。最终结果来自同一套服务筛选。未知字段、无效标签和无效响应走本机核对。
- 留存风险：模型可能误读，个人信息模式检查无法识别所有姓名。外部调用仍需复核文本和费用，真实质量、计费、时延、额度与连通性均未测。用户口令和原始截图禁止写入记录。
- 工程结论：通过
- 体验结论：已审阅
- 真人试点：未验证
- 正式上线：未验证

## 调用边界

`POST /v2/ai/meal` 使用现有会话。只接收 version=1、UUID v4 的 requestId、consent=true、1–200 字的 text。返回仅含结构化草稿、版本和可获得的用量。调用仅由后端发往固定的 HTTPS 主机，采用 [DeepSeek JSON 输出](https://api-docs.deepseek.com/zh-cn/guides/json_mode) 与 [模型规格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing) 中的 deepseek-flash。套接字超时 12 秒，不自动重发付费请求。单用户每分钟 6 次、每次启动全局 30 次，短时相同请求回放，过期后拒绝复用。此限制只适用于单进程隔离服务。

本机直接运行 RunDual.cmd 默认关闭外部调用。确有联网授权时，交互终端执行 `.\RunDual.cmd --deepseek`，Windows 当前用户解密先前保存的凭据。只在登录后点“一句话选餐 → 用 AI 辅助理解 → 同意并发送”才会发送该句话。结束进程后不再启用。请勿发送真实身份或收货信息。真实联网另记为 DEFERRED_EXTERNAL。
