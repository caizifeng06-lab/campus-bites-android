# 账号依赖与离线复验

关联 #9、#40。本次只比较现有凭据校验与替代实现，使用隔离临时依赖目录和随机生成的测试输入。结果见 [实测清单](components.json)。

## 选择依据

| 项目 | 已有 Python 标准库 | Werkzeug 3.1.9 |
| --- | --- | --- |
| 使用方式 | [hashlib.scrypt](https://docs.python.org/3/library/hashlib.html#hashlib.scrypt) 和 [secrets](https://docs.python.org/3/library/secrets.html) 提供派生、随机令牌和恒定时间比较 | [Werkzeug 密码辅助函数](https://werkzeug.palletsprojects.com/en/stable/utils/#werkzeug.security.generate_password_hash) 提供编码、校验 |
| 实测 | 原接口参数 scrypt:32768:8:3，单独的随机盐和 32 字节派生结果 | 本次安装版本默认 scrypt:32768:8:1，以字符串存放算法、盐、64 字节派生结果 |
| 兼容性 | 直接沿用旧 users 表，需目标 Python 构建提供 OpenSSL 和 scrypt | 不可将旧列直接传入新的校验器。切换需版本列与成功登录后的逐户升级 |
| 维护与许可 | 随运行时维护。隔离测试为 CPython 3.13.1、OpenSSL 3.0.15、SQLite 3.45.3。见 [Python 许可](https://docs.python.org/3/license.html) | [Pallets 的发行页](https://pypi.org/project/Werkzeug/)及本地包元数据，Werkzeug 3.1.9、MarkupSafe 3.0.4 均为 BSD-3-Clause |
| 边界 | 两种实现都通过正确口令、错误口令、独立盐三项验证。项目自行处理账号归属、会话到期和角色范围 | 密码辅助函数本身不解决 UID、跨校区授权、会话撤销与删除防复活 |

本轮保留现有标准库实现，避免改变旧账号的存储格式。测试机版本仅记录复现环境。管理员上线前应核对目标系统的安全支持周期和更新情况，不能从本次正确性检查推断生产环境安全。未新增正式运行依赖，未在服务器安装软件。

## 离线复验

下载步骤在有网络的验证机完成。示例哈希对应 Windows x64、CPython 3.13。目标平台不同需重新获取匹配包并核对摘要和许可，不能将该 Windows 扩展交给 Linux 使用。

```powershell
python -m pip download --only-binary=:all: --dest build/auth-wheels Werkzeug==3.1.9 MarkupSafe==3.0.4
Get-ChildItem build/auth-wheels/*.whl | Get-FileHash
python tools/compare_auth.py build/auth-wheels
```

复验脚本用 --no-index 在临时目录安装固定版本，通过独立 Python 进程校验后清理目录。Windows 下同进程导入本机扩展会锁定文件，已改为子进程。脚本不保存口令、盐或校验结果原文。回退只需退出验证进程，不改变现有数据库。若后续决定更换账号实现，须另做旧格式读兼容、双版本验证和管理员批准的切换演练。
