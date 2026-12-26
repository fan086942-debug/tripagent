# TripAgent 访问控制与运维

## 本机使用

默认启动只接受回环地址，浏览器打开 `http://127.0.0.1:8787/`。未启用账号时，同一台电脑上的进程使用同一个本地空间。首次启动新版服务会启用 SQLite WAL 并为旧行程添加空的归属字段。历史本地行程保留在原数据库，启用账号后不可见。关闭账号并回到本机模式可重新查看。不要用隧道或反向代理转发本机匿名模式。

## 创建账号

在项目根目录运行以下 PowerShell 命令。密码通过终端输入两次，长度为 12 到 256 字符。每个用户使用独立的随机盐和 scrypt 哈希。账号文件存放在 Git 忽略的 `data/` 下，按操作系统权限限制读写，避免放入前端静态目录。

```powershell
.\.venv\Scripts\python.exe -m accounts .\data\accounts.json alice
.\.venv\Scripts\python.exe -m accounts .\data\accounts.json bob
$env:TRIPAGENT_ACCOUNTS = (Resolve-Path .\data\accounts.json).Path
```

在设置环境变量的终端重启服务，以加载账号。账号名是行程归属标识，请勿将停用的用户名重新分配给其他人。添加账号时逐次调用管理命令，勿并发写入。账号文件缺失或无效会阻止服务启动。会话存储在单个进程的内存中，8 小时后过期，退出或重启服务使相应会话失效。

- `GET /api/session` 返回 `required` 和 `user`。本机匿名模式下分别为 `false` 和 `null`。
- `POST /api/session` 接收 `username` 和 `password` 两个 JSON 字段，成功后设置 HttpOnly、SameSite=Strict 会话 Cookie。
- `DELETE /api/session` 撤销会话并清理 Cookie。
- 账号模式下，未认证 API 请求返回 401，健康与会话接口除外。跨账号访问资源返回 404。

## 公开访问前

以下为单进程示例。先创建并设置账号文件，在受信任的本机 HTTPS 反向代理之后运行，替换为自己的域名。反向代理需保留原始 Host，覆盖转发的客户端地址与协议头，限制请求体大小，拒绝直接访问上游端口。公网模式启用 Secure Cookie 并拒绝 HTTP。

```powershell
$env:TRIPAGENT_PUBLIC = "1"
$env:TRIPAGENT_HOSTS = "trip.example.org"
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8787 --proxy-headers --forwarded-allow-ips 127.0.0.1 --no-access-log
```

`TRIPAGENT_HOSTS` 仅填域名，多个以逗号分隔。缺少公开域名或账号文件时，公网模式会拒绝启动。限流使用 60 秒滚动窗口。登录按来源地址每分钟 10 次，其他接口按账号或本机地址分别限制，生成和修改共 12 次，其他写操作 60 次，任务查询 360 次，普通读取 180 次。超过限制返回 429 和 Retry-After 响应头。多进程或多副本部署前需替换内存会话、限流及任务恢复机制。

## 数据库与故障定位

不要在运行中仅复制主数据库文件进行备份。可使用 SQLite 在线备份接口。普通读取使用只读事务，写操作使用 BEGIN IMMEDIATE。任务失败日志由 `tripagent.jobs` 输出至标准错误流。用户可以提供任务编号前八位，维护者据此查找完整编号、失败阶段与异常堆栈。限制日志访问权限，避免公开原始服务报错和用户旅行信息。

可在项目根目录用 `.\.venv\Scripts\python.exe -m unittest tests.test_access` 验证账号、限流和读写隔离。安全设计参考 [OWASP 密码存储指南](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) 和 [会话管理指南](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)。
