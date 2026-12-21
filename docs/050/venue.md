# 0.5.0 地点、窗口和菜品别名维护

适用于 [#47](https://github.com/caizifeng06-lab/campus-bites-android/issues/47) 的校内与周边目录。首次迁移后，校区和类别相同的供给继续使用其现有地点编号、窗口编号和供给编号。相同菜名不构成合并依据。

## 每个字段的影响范围

| 字段 | 范围 | 维护约束 |
| --- | --- | --- |
| place | 相同地点编号的所有供给 | 修改食堂或商户名称。同校区同类型规范化后不得重名 |
| stall | 同一个明确的校内窗口 | 保持窗口编号、营业状态和停复业代次，禁止改成同地点已有窗口名 |
| floor | 指定供给 | 楼层信息，未知为空。补录楼层不自动认定同窗口 |
| audience | 指定供给 | 适用人群说明，未知为空。该字段不授予任何操作权限 |
| aliases | 指定供给 | 菜品别名字符串数组，最多 10 个，规范化后去重校验。查询可按别名匹配 |

空白窗口、纯楼层、包含多个窗口的资料、教师窗口等含糊标注，以及周边地址都不得以“改窗口名”进行整组修改。未知窗口的公开 windowId 为空。对这些资料可以先按单个供给维护补充说明。真正拆分窗口需单独核实对应供给。已更名的地点或窗口仍按稳定编号管理，后续新增申请用现名定位，防止沿旧名错误关联。

## 隔离库操作

准备一个 UTF-8 的补丁文件，仅列需修改的字段。下例用于隔离环境。

```json
{
  "floor": "二楼",
  "audience": "师生",
  "aliases": ["午间卤味"]
}
```

命令须显式选择已初始化的数据库。程序通过隐藏输入接收有效的维护者会话令牌，依次核对会话、角色、校区权限。令牌不写在命令行。下列变量分别代表库路径、供给编号、补丁路径、当前目录版本和拟撤销的发布版本。

```powershell
python server/venue.py --db $db --offer $offer --history
python server/venue.py --db $db --offer $offer --base $version --patch $file --reason "核对现场标注"
python server/venue.py --db $db --offer $offer --base $version --patch $file --reason "核对现场标注" --publish
python server/venue.py --db $db --offer $offer --base $version --rollback $previous --reason "撤销误改"
```

先从 history 读取 catalog_version，预览受影响的编号、旧值和新值。只有追加 `--publish` 才落库，包括回退。执行回退前重新读取当前版本，使用原变更所指定的供给编号。回退仅恢复该次变更涉及的字段，若这些字段已经改变则拒绝覆盖。操作成功增加目录版本并同步更新所有受影响供给的 revision。客户端须重新获取相同版本的目录、详情与候选。

补充字段存入 venue_details。venue_audit 保存每次发布与回退的版本、目标供给、操作者、时间、依据、前后字段值、受影响编号及被回退的版本号。用户历史快照、授权与核实证据不因改名而被重写。

## 复核

执行 `python -m unittest discover -s server -p test_venue.py -v`。临时库覆盖完整 545 条原始资料。测试检查预览与发布差异、旧版本拒绝、改名后新增审核、搜索别名、同名冲突、周边地址与模糊窗口、校区越权、会话过期和回退保护。未使用真实账号或现场资料。
