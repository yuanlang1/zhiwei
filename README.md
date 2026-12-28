# 知微 · 多用户知识库问答助手

把论文、报告和课程资料分库存放，在选定的知识库内提问。知微从文档中检索证据，回答附带可点击的原文摘录和 PDF 页码，便于核对出处。

[快速启动](#快速启动) · [启用管理后台](#启用管理后台) · [服务器部署](backend/README.md#服务器部署) · [API 文档](backend/docs/api.md)

![知识库管理页面，展示私密论文库和公开报告库](docs/images/knowledge-bases.png)

## 使用场景

- **整理资料**　创建多个独立的知识库，上传 PDF、Markdown 或 TXT。可单独处理文件、批量处理或重试失败任务。
- **查证答案**　在当前库提问，查看引用编号、原文和页码。支持多轮对话、历史恢复及导出 Markdown。
- **共享知识库**　新库默认私密。公开后，所有登录用户都能阅读、下载和提问，包括访问此后新上传的文件。仅创建者可以编辑资料，个人对话彼此隔离。

将公开库改回私密后，其他用户无法再访问该库的文件、引用和会话。此前下载的副本无法收回。

## 快速启动

以下命令适用于 Windows PowerShell。准备 Git、Docker Desktop、uv、Python 3.12 和带 Corepack 的 Node.js 22。启动 Docker Desktop，确认本机的 3000、2024 和 8000 端口可用。

### 1. 获取项目并配置模型

```powershell
git clone https://github.com/yuanlang1/zhiwei.git
Set-Location zhiwei
Push-Location backend
uv sync --locked --extra dev
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
Pop-Location
```

编辑 `backend/.env`，按[后端配置模板](backend/.env.example)填写以下参数。

| 变量 | 用途 |
| --- | --- |
| `EMBEDDING_API_KEY` | 阿里云百炼向量服务密钥，默认模型为 `qwen3.7-text-embedding-flash` |
| `LLM_BASE_URL` | 问答模型的 OpenAI 兼容接口地址 |
| `LLM_API_KEY` | 问答模型服务密钥 |
| `LLM_MODEL` | 支持工具调用的问答模型名称 |

> 入库和检索会把文本片段或检索词发送给向量服务。问答模型会收到问题、会话上下文和相关原文。使用私密资料前，请确认模型服务符合你的数据使用要求。密钥只放在服务端。

### 2. 启动三个服务

每个终端都从仓库根目录开始执行。先启动后端，等待数据库迁移完成，再启动 Worker 和前端。

**终端一 · Chroma 和 FastAPI**

```powershell
Set-Location backend
docker compose up -d chroma
.\start.ps1
```

**终端二 · 文档处理 Worker**

```powershell
Set-Location backend
uv run --env-file .env python -m app.worker
```

**终端三 · Next.js 前端**

```powershell
Set-Location fronted
corepack pnpm install --frozen-lockfile
.\start.ps1
```

### 3. 验证第一次问答

1. 打开 [知微首页](http://localhost:3000)，注册并登录。每个账号都有一个私密的「我的知识库」。
2. 进入「知识库文件」，上传一份有文字内容的 PDF，点击「处理」并等待状态变为「可问答」。
3. 针对文档提问，点击回答中的引用核对摘录和页码。

若文件一直排队，先检查终端二的 Worker 是否在运行。若登录页无法连接后端，检查 [FastAPI 健康状态](http://127.0.0.1:2024/health) 和[前端代理配置](fronted/.env.example)。

## 启用管理后台

从仓库根目录执行一次，使用尚未注册的用户名，按提示输入两次 8 至 128 位的密码。项目不附带默认管理员密码。

```powershell
Set-Location backend
uv run --env-file .env python -m app.manage create-admin admin
```

在首页使用管理员账号登录，自动进入[管理后台](http://localhost:3000/admin)。可通过「返回用户端」和「管理后台」切换视图。

![管理员概览，展示测试账号的回答趋势、文档分布和服务状态](docs/images/admin-overview.png)

| 页面 | 功能 |
| --- | --- |
| 数据概览 | 查看用户、知识库、文档、近七日回答量及服务状态 |
| 用户管理 | 创建账号、禁用或启用、重置密码及变更系统角色 |
| 知识库管理 | 按库名或创建者筛选，填写原因下架公开库，恢复共享资格 |
| 文档与任务 | 查看处理进度、耗时和失败原因，重试最新失败任务 |
| 系统日志 | 查看操作人、操作时间、对象和执行结果 |

管理员可以查看库名和归属，后台隐藏私密文件名、正文及他人对话。禁用用户会撤销其登录会话并将公开库转为私密。恢复账号或共享资格后，须由创建者主动重新公开。

开户或重置密码时，后台仅显示一次临时密码。持有者可以设置新密码并接管账号，请仅向可信人员授予管理员权限，并将临时密码私下交给用户本人。

## 技术与目录

| 目录 | 内容 |
| --- | --- |
| [fronted/](fronted/README.md) | Next.js、React、TypeScript，提供聊天、文件管理和后台界面 |
| [backend/app/](backend/app/) | FastAPI、LangGraph、SQLAlchemy，提供鉴权、问答、任务处理及管理接口 |
| [backend/migrations/](backend/migrations/) | Alembic 数据库迁移 |
| [backend/deploy/](backend/deploy/) | Nginx 同域代理与 HTTPS 部署配置 |
| [backend/tests/](backend/tests/) · [fronted/tests/](fronted/tests/) | 后端测试和 Playwright 浏览器测试 |

Worker 负责解析和切片。查询时，Chroma 向量检索与 SQLite FTS5 关键词检索分别排序，通过 RRF 合并结果。应用限定检索范围为当前知识库，并在返回引用前重新校验访问权限。详见[实现说明](backend/docs/implementation.md)。

## 测试与维护

在仓库根目录执行以下命令。浏览器测试会启动独立服务，请先停止正在运行的 Next.js 开发进程。

```powershell
Push-Location backend
uv run --locked --extra dev pytest -m "not integration"
Pop-Location

Push-Location fronted
corepack pnpm typecheck
corepack pnpm lint
corepack pnpm build
corepack pnpm exec playwright install chromium
corepack pnpm test:e2e
Pop-Location
```

- **升级**　先停止 Web 和 Worker，备份业务数据、原文件及 Chroma 存储，再启动新版本。旧版按用户名共享的知识库升级后设为私密。已使用公开或私密模式的知识库升级管理员版本时保留可见性。
- **部署**　参阅[后端部署与数据迁移](backend/README.md)、[前端配置](fronted/README.md)和[接口定义](backend/docs/openapi.json)。
- **验证**　参阅[后端验证记录](backend/docs/verification.md)与[浏览器验证记录](fronted/docs/verification.md)。

前端基于 [Agent Chat UI](https://github.com/langchain-ai/agent-chat-ui) 开发，保留[上游来源记录](fronted/UPSTREAM.md)和[原始 MIT 许可证](fronted/LICENSE)。
