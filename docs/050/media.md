# 0.5.0 云端图片迁移与撤回

对应 [#47](https://github.com/caizifeng06-lab/campus-bites-android/issues/47)。迁移从 Git 提交 `1beef199e448b22560f57f55f451a0be9cc72ec7` 读取只读快照。业务服务启动后只读云库。运维时不需要 Android 工程、图片目录或 Git 历史。首次迁移和重做验收需要保留该提交。

## 来源与公开范围

旧版只对有资料链接的记录按类型、校区、地点、窗口、菜名、规格精确匹配。迁移先将这六项与旧 `PhotoCatalog.kt` 对齐，再由 `menu_ids` 转到当前供给编号。编号稳定后，价格变化无需重新匹配。源记录重复、未映射、文件缺失、作者或许可与旧[署名清单](https://github.com/caizifeng06-lab/campus-bites-android/blob/1beef199e448b22560f57f55f451a0be9cc72ec7/docs/图片来源.md)不符均阻止导入。缺图没有关键词回退。

| 历史分类 | 供给数 | 迁入与公开规则 |
| --- | ---: | --- |
| 同款参考 | 116 | 90 份 JPEG，保留原始缩略图字节、作者、文件页、许可名称及链接。统一标注同款参考，不能宣称本店实拍 |
| AI 示意 | 7 | 旧图块 12、21、23、24、26、30，其中 24 关联两项。两个原始 PNG 与图块编号留作核查。缺独立授权证据，隔离保留，不公开拼图和图块 |
| 缺图 | 422 | 无绑定，无图片 URL。展示紧凑文字行或通用占位 |

参考图许可按旧版文件页与署名清单记录。CC BY 2.0 有 10 张，CC BY 3.0 有 3 张，CC BY-SA 2.0 有 14 张，CC BY-SA 3.0 有 13 张，CC BY-SA 4.0 有 39 张，CC0 有 4 张，公有领域标注有 7 张。核对范围限于固定提交的两份授权记录及文件，未重新走访商家或逐个联系作者。发现疑问应立即撤权，重新核对后再做新的受控导入。

## 迁移、读取与一致性

- 运行 `python tools/migrate.py --db <隔离库> --out <报告目录> --preview` 先在临时副本预演。检查 `reconciliation.csv` 的旧编号、供给编号及 media 字段。移除 `--preview` 才写入指定库。该命令在同一事务中调用 `import_media.load`。首次导入应新增 123 个绑定，重跑新增 0。已有替换和撤下标记优先。
- `media_blobs` 以 SHA-256 保存文件、类型和像素尺寸。`media_assets` 记录对象键、来源、许可、审核依据与状态。`offer_media` 按供给、显示顺序记录关联及修订号，当前首图顺序为 0。`media_releases` 记录版本、操作者、时间、原因、旧值和新值。撤回不删除审计链。
- 公开目录中的 `media` 为可展示图片或 null。只在获批、署名与授权齐备、供给仍有效时返回。保留 `kind`、`asset`、`revision`、`width`、`height`、`author`、`source`、`license`、`terms`、`sha256` 和 `url`。客户端按 API 服务前缀拼接相对路径 `/v2/media/{供给编号}/{绑定修订号}/{摘要}`，不从来源网页抓图。
- 取图时重新检查当前绑定、授权和摘要。不符返回 404。响应包含 `Cache-Control: no-store`。客户端仍需关闭图片磁盘缓存，令旧请求无法覆盖新会话、新目录或新图片。换图和撤图时清理对应内存条目。客户端运行时行为由 S3 至 S5 另行核验。

## 维护与回退

管理命令只在有权访问目标数据库的隔离环境运行。令牌通过隐藏输入读取，不写进命令行或仓库。每次复核数据库中的有效会话、维护角色、校区与媒体版本。使用 `history` 取得当前 `media_version`，用它填入 `--base`。所有修改默认只预览，核对后原命令加 `--publish` 才生效。冲突时重读并重新判断，不能直接更换版本号重放。

```powershell
python tools/import_media.py --db $db history --offer $offer
python tools/import_media.py --db $db replace --offer $offer --asset $asset --base $version --reason "核对同款和授权后换图"
python tools/import_media.py --db $db withdraw --offer $offer --base $version --reason "该供给图片不符"
python tools/import_media.py --db $db rollback --offer $offer --base $version --reason "撤销本供给上一次变更"
python tools/import_media.py --db $db revoke --asset $asset --base $version --reason "授权存疑"
```

换图仅能绑定已核准对象。维护者须核对具体菜品、规格、地点和出处。单条撤图只影响该供给。回退以新版本恢复该项前值，旧 URL 继续失效。整图撤权要求具备所有当前及曾关联校区的维护权限，即使已解绑定也可执行。此后不能通过普通回退或重复导入恢复该图。新增文件或重新授权需单独审核并受控导入，当前命令不接受任意文件或外部网址。

## 隔离复跑

在仓库根目录运行 `python -m unittest discover -s server -p test_media.py -v`。测试使用进程内 SQLite 或临时目录，覆盖全量来源、重复导入、角色与校区、失效授权、摘要不符、供给删除、事务中断、替换与回退、跨校区撤权、先解绑后撤权、管理命令和 WSGI 读取。双客户端 HTTPS 验收另由整体脚本执行。
