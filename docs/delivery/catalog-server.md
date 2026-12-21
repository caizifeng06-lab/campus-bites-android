# US01、US30 服务端供给与媒体复核

2026-12-22。开发检查，不计正式轮次。工作树同步到 6d9926b 时复测，含未提交的本次服务代码。合成用户、固定业务时钟、临时数据库、WSGI 及本机回环；未使用正式库、真实用户或外部服务。

## US01 先查可买的菜

学生查一家食堂的同名菜，区分窗口、供给和已审核价格。原服务已按业务日、餐次和窗口代次核实供应。补测发现两个同名窗口的核实凭据发生错配或现价丢失，原接口仍可能显示“供应”。过期后旧核对时间丢失。先增 test_catalog 中 test_different_windows_and_crossed_evidence_fail_closed 与 test_supply_proof_and_expiry_do_not_replace_reference，两项均红。

修复后，公开列表、详情、对比、推荐及选定共用同一目录投影。placeId 直接取门店主键，跨分店和窗口各自独立。周边、仅楼层或模糊窗口的 windowId 为 null。referencePriceCents 保留历史价，source、date 是目录来源与日期。有效供应的 verifiedAt、expiresAt 是秒级核实与到期时间，supplySource 为“维护者复核”，不公开投稿证据。上一份本餐核实的 lastVerifiedAt、lastExpiresAt 供过期说明使用，不作有售证明。supplyState 取 verified、pending、expired、conflict、closed、unavailable。错店、缺价、时间异常等不合格记录显示待核实，保留缺价排除理由。供给管理沿用 POST /v1/changes 和 /v1/changes/{id}/review，审批与核实在同一事务生效。

- python -m unittest discover -s server -p test_catalog.py -k supply_proof -k crossed_evidence -v 两项通过。
- python -m unittest discover -s server -k CatalogTest -k RankingTest -k Public -k Reversion 共 59 项通过。

## US30 再核对图片是否可用

对应 #45。原服务支持可撤回的已迁移参考图。新增 4 项投稿、审图、撤回和举报 WSGI 断言，均先返回 404；另测记餐读回时，旧响应无当前对应图。修复过程中追加两项边界，发现授权过期后旧分页标记仍返回 200、关闭图片后旧地址仍返回 JPEG，再改为分页冲突 409 和旧图 404。

- GET /v2/media-missing?campus=… 供该校区维护者查缺图。GET /v2/media-changes 列本人和有权限审核的最近 200 项。GET /v2/media-changes/{id} 查单项详情，含待审投稿的处理后影像或被举报的当前图，非本人且未授权返回 404。
- POST /v2/media-changes 使用本人会话，提交 id（UUID）、offer、base（media_version）、revision（供给修订）、operation（submit 或 report）、reason。投稿增加 photo，含 jpeg、可选 variants、kind 为本店实拍、author、license 为作者授权、consent 为 true、capturedAt 及 validUntil（秒）。实拍授权最多 366 天，公开署名至多 32 字。仅收长度和尺寸受限的标准 Base64 基线 JPEG，长边最多 2048，原图与至多两张更小的等比例变体合计不超过 1 MiB。服务端检查结构并剥离 APP 与注释元数据。拍摄内容、署名权利及缩略图一致性需独立审核员实际核对，服务端未使用图像识别或像素比对。
- POST /v2/media-changes/{id}/review 提交 ok 与 reason。需校区权限，不能自审，也不能处理自己投稿照片的举报。复核供给、版本与授权期，拒绝或撤销待审原件时清理未共享的载荷。POST /v2/media-changes/{id}/withdraw 提交 reason。原作者可撤回自己的授权，另一个版本不会被连带移除。审核通过的错图举报只下架该目标绑定，旧回退不可复活；保留处置、审核与撤回记录。
- 新 media_changes 与 media_variants 为增量建表。继续使用 media_assets、media_blobs、media_releases 与 offer_media。有效媒体新增 offerId、status、capturedAt、validUntil、variants。没有约定截止日期的旧参考图 validUntil 为 null；有原图而无缩略图时 variants 仅含原图，不插值。每条变体含 width、height、sha256、url；URL 仍按供给、修订与摘要绑定。media_version 随显式发布、举报采纳和撤回递增，时间到期另由 validUntil 和服务端请求校验。图片响应不缓存。
- GET /v2/me 和 /v2/me/meals 只有带 offer 的记录投影当前合规 media 和 media_version。缺图、撤图或不允许显示时为 null。账本、旧回执和撤销快照不复制照片元数据。
- python -m unittest discover -s server -k MediaChanges -k MediaTest -v 共 14 项通过。覆盖重放、复用请求号、越权、过期、撤权、拒绝、跨店错绑、错图举报、缩略图读取、撤回以及旧 URL。合成 JPEG 原图和变体仅用作验证协议和隐私清理的测试字节，没有写入演示数据。

## 验证范围

python -m unittest discover -s server -v 共 131 项通过，22.621 秒。git diff --check -- server 通过。python tools/experience.py start 已运行，check 仍缺并行开发中的本次体验记录。真实 APK 验收、权限与双端画面由主负责人继续。US01-01 的真实食堂核价仍为 FIELD_PENDING。没有发布、没有真实投稿或真人试点。部署前应依仓库规程验证一致副本升级，回退时保留授权撤销记录，不回灌历史库。
