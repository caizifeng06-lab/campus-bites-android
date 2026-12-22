# 食间 0.5.0 在线目录与审核

使用完整 [服务端](README.md)、[公开 API](../docs/050/S1.md)、[变更契约](../docs/050/contract-v2.md)和[回退步骤](../docs/050/migration.md)。程序只建表，授权迁移后才能提供目录。初始化、变更和媒体版本由服务器管理。

1. GET /v2/bootstrap 核对业务日与范围，GET /v1/menus 读取在线参考，GET /v1/catalog 查询当前校区、日期和餐次。分页带首屏版本。周边与未核实只能作参考。
2. 稳定供给由窗口、菜品与规格关联。窗口关闭立即影响可选状态，复业后按新代次重新核实。明确窗口号才参与同窗替换。历史参考价不能直接当作当餐报价。
3. POST /v1/changes 携证据提交。另一位有权维护者在 POST /v1/changes/{id}/review 核对旧值、校区、修订和窗口代次。拒绝自审、越区和过期提交。更正也须有版本及审计。
4. 调价后两端重读，确认餐保留原价。图片以 [媒体版本](../docs/050/media.md) 失效。配置和权重按 [政策](../docs/050/policy.md) 管理。控制台与双评分为[下一版](../docs/next/README.md)范围。

[0.4.0 原始目录说明](https://github.com/caizifeng06-lab/campus-bites-android/blob/1beef199e448b22560f57f55f451a0be9cc72ec7/server/catalog.md)仅供旧版本审计。
