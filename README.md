# 抽奖管理平台

一个可通过 Docker Compose 直接部署的抽奖 Web 应用。后端使用 FastAPI、SQLAlchemy 2 和 PostgreSQL，前端为 FastAPI 静态托管的原生 HTML/CSS/JavaScript。

适合客户答谢、活动现场、社群福利等匿名抽奖场景。参与者无需注册或填写个人信息，打开活动链接后即可直接抽奖。

## 在线部署

- 管理台：<https://lucky.yaoheqi.xyz/>
- 参与页：`https://lucky.yaoheqi.xyz/c/{slug}`

线上环境使用宿主机 Caddy 提供 HTTPS，应用入口只绑定本机回环地址，业务数据库使用内存存储。重启或重建数据库容器后活动数据会清空，生产使用前请确认这符合活动要求。

## 功能

- 即抽即发：可按预计总参与人数动态计算中奖概率，或按总时间为奖品生成隐藏的随机释放时刻；每次参与立即返回中奖或未中奖结果，库存发完即结束。
- 人数开奖：达到目标参与人数时，随机抽取不超过计划中奖人数和实际库存的人数。
- 定时开奖：到达指定结束时间后统一开奖，公开查询请求与后台扫描任务均可触发。
- 并发控制：所有参与和开奖先锁定活动行，奖品分配使用 `FOR UPDATE SKIP LOCKED`，并由参与者和奖品唯一约束兜底。
- 开奖幂等：活动状态在行锁保护下由 `open` 原子更新为 `completed`，重复触发不会重复分配。
- IP 防重复：同一来源 IP 在同一活动中只能参与一次，IP 经 HMAC 摘要后存储，不保存明文地址。
- 奖品导入：支持粘贴 TXT / JSON Lines，或上传 UTF-8 编码的 TXT / CSV；支持预检、格式识别、前 10 条预览和逐行错误。
- 管理功能：令牌登录、连续完成创建/导入/发布、活动详情、复制或导出参与链接、结果 CSV 导出，以及二次确认后清空全部数据。
- 访问防护：Nginx 对抽奖接口按 IP 限速并限制并发，数据库唯一约束阻止同一 IP 重复领取。
- 中奖凭证：中奖用户可以在结果页下载自己的奖品 JSON。
- 简单加密：奖品 JSON 使用 AES-256-GCM 加密存储，前端脚本在镜像构建时压缩并混淆变量名。

## 工作流

管理端采用连续向导：创建活动后直接进入奖品导入；确认导入后可立即发布；发布后停留在活动详情，可以打开参与页、复制参与链接、导出链接 TXT 或导出结果 CSV。清空数据需要二次确认并输入“清空”。

即时开奖支持两种控制方式：

- 按总参与人数：中奖概率为剩余奖品数除以剩余参与名额，保证达到预计人数时库存发完。
- 按总时间：奖品在发布时间到设定时间之间随机释放，时间到达后剩余奖品全部开放，库存发完结束。

## 技术架构

```text
Browser
  -> Caddy HTTPS
  -> Nginx IP 限流 / 并发限制
  -> FastAPI API + 静态页面
  -> PostgreSQL
```

- `app/`：FastAPI 路由、抽奖事务、数据库模型和静态页面。
- `tests/`：解析器、加密、抽奖逻辑和 Docker Compose E2E 测试。
- `nginx/`：抽奖接口按 IP 限速和并发限制。
- `deploy/`：宿主机 Caddy 反向代理片段。

## 一键部署

仓库内提供可重复执行的一键脚本：

- Windows：双击 `scripts/start-windows.bat`，脚本会创建 `.venv`、安装依赖并直接启动本机 Uvicorn，不调用 Docker Compose。需要本机 PostgreSQL（默认 `localhost:5432/lottery`）；支持 `stop`、`restart`、`status`、`logs`。
- Ubuntu / 生产环境：先确保 Docker Engine、Compose v2 和 Caddy 已安装，再执行 `chmod +x scripts/deploy-ubuntu.sh && ./scripts/deploy-ubuntu.sh`。脚本首次运行会创建权限为 `600` 的 `.env`，并用 `openssl` 自动生成随机密钥；支持同样的运维参数。

1. 创建环境配置：

   ```powershell
   Copy-Item .env.example .env
   ```

2. 修改 `.env` 中的 `POSTGRES_PASSWORD` 和 `ADMIN_TOKEN`。

3. 启动：

   ```powershell
   docker compose up -d --build
   ```

4. 打开 `http://localhost:8000`，输入 `.env` 中配置的管理员令牌。

数据库表会在应用启动时自动创建。`docker compose ps` 可查看数据库、应用和 Nginx 健康状态。公网只需开放 `APP_PORT`；`APP_INTERNAL_PORT` 仅绑定主机回环地址，用于本机调试和端到端测试。

生产环境可使用 `docker compose -f docker-compose.prod.yml up -d --build`。该配置将入口绑定到 `127.0.0.1:18000` 供宿主机 Caddy 代理，并使用内存数据库；容器重建或服务器重启后业务数据会清空。

## 使用流程

1. 在管理台创建草稿。即时开奖需选择预计总参与人数或奖品释放时间；统一开奖模式必须配置中奖人数。
2. 打开活动详情并导入奖品。JSON Lines 每行可为对象或标量；纯文本每个非空行是一份奖品；CSV 第一行为表头，之后每行是一份奖品。
3. 发布活动。发布后不能再导入奖品。
4. 将公开地址 `/c/{slug}` 提供给参与者。
5. 活动完成后从详情页导出 CSV。

即抽即发模式的中奖总量就是实际导入库存。按人数时，系统使用“剩余奖品数 / 剩余参与名额”动态抽取，达到预计人数时保证发完；按时间时，每份奖品在发布至设定时间之间随机释放，到时未领取的奖品全部开放，之后继续参与即可领取，库存发完后活动结束。统一开奖不会超过计划人数、参与人数或实际库存。

## 本地开发

本地 Python 进程仍需要 PostgreSQL。可只启动数据库，然后将连接串指向本机映射的 PostgreSQL；最简单的开发方式仍是使用 Compose，并在修改后重新构建应用容器。

运行聚焦测试：

```powershell
python -m pytest -q
```

API 文档位于 `http://localhost:8000/docs`，健康检查位于 `/health`。

常用 API：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/admin/campaigns` | 创建草稿活动 |
| `POST` | `/api/admin/campaigns/{id}/prizes/import` | 导入奖品 |
| `POST` | `/api/admin/campaigns/{id}/publish` | 发布活动 |
| `GET` | `/api/public/campaigns/{slug}` | 查询公开活动和当前 IP 结果 |
| `POST` | `/api/public/campaigns/{slug}/participate` | 匿名参与抽奖 |
| `DELETE` | `/api/admin/data` | 清空全部活动数据 |

管理员 API 使用 `Authorization: Bearer <ADMIN_TOKEN>`。参与接口不接受客户端提交的姓名或参与者标识，参与身份由服务端根据 IP 的 HMAC 摘要生成。

## 主要环境变量

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `DATABASE_URL` | SQLAlchemy PostgreSQL 连接串 | Compose 自动配置 |
| `ADMIN_TOKEN` | 管理 API Bearer 令牌 | `change-this-token` |
| `IP_HASH_SECRET` | IP 匿名摘要密钥 | 必须在生产环境设置 |
| `PRIZE_ENCRYPTION_KEY` | 奖品 AES-GCM 加密密钥 | 必须在生产环境设置且不可丢失 |
| `DRAW_SCAN_SECONDS` | 定时开奖扫描间隔秒数 | `15` |
| `APP_PORT` | Nginx 公网入口端口 | `8000` |
| `APP_INTERNAL_PORT` | 仅绑定 `127.0.0.1` 的应用调试端口 | `8001` |

生产环境必须为 `ADMIN_TOKEN` 和数据库密码设置独立的长随机值，并将 `.env` 排除在版本控制之外。
Compose 会强制应用信任内置 Nginx，并由 Nginx 覆盖 `X-Forwarded-For`。部署时不要把 `APP_INTERNAL_PORT` 改为非回环地址，以免绕过限流。

## 安全说明

- `.env` 只保存在部署主机，不提交到 GitHub。
- 奖品内容使用 `PRIZE_ENCRYPTION_KEY` 进行 AES-GCM 加密，密钥丢失后无法解密历史奖品。
- 前端混淆只用于增加阅读成本，抽奖规则和密钥不会放入浏览器。
- 共享公网 IP 的多人会被视为同一参与者，这是 IP 防重复策略的固有限制。

## 测试

```powershell
python -m pytest -q
python -m compileall -q app tests
node --check app/static/admin.js
node --check app/static/campaign.js
```
