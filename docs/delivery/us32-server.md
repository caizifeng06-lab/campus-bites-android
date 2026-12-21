US32 服务端开发检查，2026-12-22，P0 初建，不计正式轮次
基线 73d5cec，服务代码与 0221e02 相同。使用合成学生、固定时钟、独立 SQLite 临时库或内存库和本机回环测试服务。此为手写脱敏摘要，未包含身份、请求内容或原始日志。

用户任务
在丽湖设置常用校区，换设备读回档案、收藏和记餐回执。旧资料迁移或局部恢复后不再看到已删除的餐。保留同一请求回放不重复记账、私有账本按账号隔离的行为。

US32-03/04 升级、回退、保留删除版本
python -m unittest discover -s server -p test_legacy.py -v
- test_torn_restore_equal_revision_delete_wins_in_either_order。两个合成档案第 4 版各有写入和删除回执，顺序相反。修复前导入 1、删除 1。改为检查最新修订所有摘要，核实删除优先。修复后两者均按第 4 版删除处理，不恢复历史。
- test_receipt_only_delete_survives_upgrade_and_snapshot_replay。删除回执为第 5 版，用户行恢复至第 0 版。修复前可直接使用空账本。现在迁移前返回 503 migration_required，迁移后第 5 版，重放第 4 版快照不复活，旧第 0 版写入返回 409。
- test_incomplete_migration_marker_does_not_authorize_a_fresh_ledger。移除已迁移账本及其从表，仅留迁移标记。修复前允许空账本读取。现在返回 503，迁移重跑主动中止以免误报成功。须取回一致账本并复核。最初构造样本触发外键约束，补齐同样本从表移除后复现。
- test_only_a_matching_newer_put_can_supersede_a_delete。第 3 版删除后收到第 4 版快照，分别有、无对应写入回执。原先均导入，现在只导入有一致回执者，不一致者隔离。
修复后 10 项通过，包括存量迁移、回滚和预览。

US32-01/03 云配置、未知写入、跨校区
python -m unittest discover -s server -p test_ledger.py -v
- test_subresources_and_lost_reply_use_committed_profile_campus。丽湖配置 v2、粤海配置 v1。修复前学生成功切换丽湖后，写入响应、回放、收藏、餐账、反馈、历史、报表、回执仍返回空校区及 v1。改为同事务按本人最新校区查询元数据。全部读回丽湖和 v2，切回粤海后旧回执返回当前粤海 v1，不返回过期正文。
修复后 8 项通过，包括越权、并发与去重。接口字段、版本号及数据库表结构不变。

相邻回归
python -m unittest discover -s server -p test_media.py -k wsgi
python -m unittest discover -s server -v
git diff --check -- server
第一次完整运行发现媒体维护者单测仅装配账号表组、缺迁移标记表。将已有迁移标记表纳入基础账号建表过程，保留原断言，定向 1 项通过。第二次完整服务端 117 项通过，用时 19.176 秒，无跳过。server 差异检查通过。
python tools/experience.py start 已运行。python tools/experience.py check 在并行开发期间提示尚缺本次体验记录，由主负责人随安卓与用户体验复测补齐。尚无本次 APK、双设备体验、真人试点或上线结论。未改生产、未生成发布包。完全丢失较新数据和所有回执的旧备份不能作为回退依据，仍需使用一致备份与增量核对。
