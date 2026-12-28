# 知微前端

保留 React、Next.js 和 Agent Chat UI 的界面组件。使用 FastAPI 提供的同域账户、文件、会话、引用和 SSE 接口。上游来源见 [UPSTREAM.md](UPSTREAM.md)。

## 本地启动

先按 [后端说明](../backend/README.md) 启动 Chroma、Web 与后台任务进程。随后在本目录运行。

```powershell
corepack pnpm install --frozen-lockfile
.\start.ps1
```

浏览器打开 http://localhost:3000。Next.js 默认将 `/api/` 转发到 `http://127.0.0.1:2024`。后端地址有变化时，在 `.env.local` 设置 `ZHIWEI_BACKEND_URL`。生产环境由 Nginx 处理同域转发。

在登录页点击「注册新账号」，输入唯一的用户名和密码。登录后可使用自动创建的「我的知识库」。在「知识库管理」(`/knowledge-bases`) 新建、搜索或管理多个库，点击卡片右上角的「…」修改名称和可见性或确认删除。新库默认为私密。所有登录用户均可在「共享知识库」中查看他人公开的资料、下载和问答，个人对话相互独立。只有所有者可以上传、处理或删除文件。回答可点击引用核验原文，并从历史会话导出 Markdown。

## 验证

```powershell
corepack pnpm typecheck
corepack pnpm lint
corepack pnpm build
corepack pnpm exec playwright install chromium
corepack pnpm test:e2e
```

浏览器测试自动启动临时 SQLite、FastAPI、内嵌 Chroma 和受控模型。可设置 `ZHIWEI_E2E_CHANNEL=chrome` 或 `msedge` 使用本机浏览器。测试使用临时账号和文件。

## 管理后台

按[管理员说明](../README.md#启用管理后台)创建管理员。首页登录后进入 `/admin`，可查看数据概览、用户、知识库、文档与任务和系统日志。管理员可切回用户端，普通用户访问管理页面会回到首页。使用后台生成的临时密码登录后，先设置新密码再重新登录。

## 上游项目

[Agent Chat UI 原始说明](docs/agent-chat-ui.md)保留了上游演示及部署步骤。知微使用本仓库的 FastAPI 后端，启动时按上面的本地配置执行即可。
