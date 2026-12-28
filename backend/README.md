# 知微后端

FastAPI 提供文件、会话和流式接口。LangGraph 运行 `llm` 与 `toolNode`。业务数据使用 SQLite + SQLAlchemy，向量使用自建 Chroma，关键词使用 SQLite FTS5。前端在 `../fronted/`，保留 React/Next.js。

## 本地启动

在 `backend/` 下执行。Windows 本地启动脚本会先执行迁移。已有旧数据库第一次升级时会生成 SQLite 备份。

```powershell
uv sync --locked --extra dev
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up -d chroma
.\start.ps1
```

入库和语义检索使用阿里云百炼的 `qwen3.7-text-embedding-flash`。在服务端 `.env` 中将 `EMBEDDING_API_KEY` 设为百炼 API Key。默认使用北京地域公共地址，也可以把 `EMBEDDING_BASE_URL` 设为控制台提供的业务空间专属 OpenAI 兼容地址。已有 `.env` 时，将 `EMBEDDING_MODEL`、`EMBEDDING_BASE_URL` 和 `CHROMA_INDEX_VERSION` 按模板更新。问答需另行设置 `LLM_BASE_URL`、`LLM_API_KEY` 和支持工具调用的 `LLM_MODEL`。[百炼 Embedding 接口](https://help.aliyun.com/zh/model-studio/embedding-interfaces-compatible-with-openai/)

另开一个终端运行唯一的后台工作进程。Web 和 worker 使用相同的 `.env` 与数据目录。

```powershell
uv run --env-file .env python -m app.worker
```

FastAPI 地址是 `http://127.0.0.1:2024`。从前端登录页点击「注册新账号」，也可以运行 `uv run --env-file .env python -m app.manage create-user yourname` 从命令行创建账号。接口文档位于 `http://localhost:3000/api/docs`。上传文件后点击“处理”或“全部处理”。

多知识库版本升级前请先停止 Web 和 Worker 并备份数据。启动脚本自动升级到 `0004_admin`。跨过 `0003_library_sharing` 时旧版成员共享库设为私密，原有成员记录保留但停止授权。所有者可按库设置公开，所有登录用户都能访问公开库的原文件并独立提问。无需重建索引。

## 系统管理员

首次创建管理员运行 `uv run --env-file .env python -m app.manage create-admin admin`，交互输入密码。使用未注册的用户名。命令和 Web 服务必须指向相同的数据目录。已有账号默认保留普通用户角色，已有公开或私密设置保持不变。管理员系统角色不增加库级访问权限。Worker 在运行期间独占数据目录的 `worker.lock`。

## 旧数据迁移

先停止旧版 Web 与 worker，保留 SQLite、原文件和 Qdrant 数据卷。新版按如下顺序迁移元数据。旧表保留为 `legacy_documents` 和 `legacy_index_jobs`，旧会话因缺少可信归属保留在旧数据中。

```powershell
uv run --env-file .env python -m app.manage migrate
uv run --env-file .env python -m app.manage create-user yourname
uv run --env-file .env python -m app.manage import-legacy yourname
```

导入后的文档保持原文件 ID 和上传时间，状态为“待处理”。在该账号知识库中执行“全部处理”生成 Chroma 与 FTS 索引。确认原文、页码与数量后再停用旧 Qdrant 服务。需要回旧版本时，停新版并从旧备份启动旧代码和旧卷。新版期间新增的数据需先单独导出或备份。

## 服务器部署

设置 `CORS_ORIGINS` 为用户实际访问的 HTTPS 源，例如 `'["https://zhiwei.example.com"]'`。在 `deploy/tls/` 放入 `fullchain.pem` 和 `privkey.pem`，或用 `ZHIWEI_TLS_DIR` 指向证书目录。

```sh
docker compose --profile server up -d --build
```

Nginx 负责 HTTPS 与 SSE 转发。业务数据和原文件在 `application_data`，向量在 `chroma_storage`。运行单个 Web 进程及单个 worker。备份前先停止写入，备份业务卷和向量卷；可从原文件重新处理恢复索引。需要迁移本地历史数据时，在启动容器前将已有业务数据导入数据卷。

按库重建向量时，同一知识库的查询继续使用现有集合，Worker 暂缓该库的写入。新集合通过数量检查后生效。

```sh
docker compose --profile server exec worker python -m app.manage rebuild-index --knowledge-base-id <知识库UUID>
```

## 测试

```powershell
uv run pytest
$env:TEST_CHROMA_PORT = "8000"
uv run pytest tests/test_integration.py
```

真实百炼验证需配置密钥并设置 `RUN_DASHSCOPE_TESTS=1`，会消耗账户配额。接口说明和数据关系见 [API](docs/api.md) 与 [实施说明](docs/implementation.md)。

服务器性能验收使用专用测试账号和空的私密知识库。优先选择本人私密的「我的知识库」，否则仅在本人只有一个私密库时使用该库。脚本生成 100 份合成文件并执行 100 次带引用的问答。它逐项记录耗时，按 8 秒和 5 秒判断两个 P95。运行结束后，测试知识库保留这些验收数据。环境说明填写服务器的 CPU、内存、网络和模型，外部调用耗时从同次运行的服务端或模型提供方记录补入验收报告。

```sh
uv run --locked --extra dev python scripts/acceptance.py --url https://your-server --origin https://your-server --username acceptance --environment "CPU、内存、网络、模型"
```
