# 知微 API

文件、会话和账户 JSON 接口使用 `ServiceResponse[T]`，字段为 `code, success, data, message, other`。成功 `code=0`，错误保留 HTTP 状态。上传部分失败保存在 `data.rejected`。文件下载、Markdown 和 SSE 使用各自的媒体类型。

登录设置 `zhiwei_session` HttpOnly Cookie。同域浏览器自动携带，OpenAPI 中使用 `SessionCookie` 认证方案。测试客户端对写请求应设置允许的 `Origin`。需要登录的接口在会话无效时返回 401，无权操作返回 403，无权读取的资源返回 404。

| 编号 | 方法及路径 | 返回 |
| --- | --- | --- |
| API-00 | `POST /api/auth/login` | `200`。提交 `username,password`，返回账户信息并设置 Cookie。尝试次数超限返回 `429`。 |
| API-01 | `POST /api/knowledge-bases/{kb_id}/documents` | `207`。multipart 字段 `files`。返回 `data.accepted,rejected`。 |
| API-02 | `POST /api/documents/{id}/process` | `202`。可提交 `idempotency_key` UUID。失败文件可重试，已可问答的 PDF 可提交 `{"reprocess":true}` 重新处理。对新任务，同一幂等键和同一参数返回原任务，改变参数或文件返回 `409`。 |
| API-03 | `GET /api/documents/{id}` | `200`。文件状态、失败原因及最近任务。`reprocessing` 表示已可问答的文件还有重新处理任务在排队或执行。 |
| API-04 | `POST /api/conversations/{id}/messages` | `201`。提交 1–2000 字的 `question` 和 UUID `client_request_id`，返回回答和引用。资料问答遇到没有可问答文件的知识库时返回 `422`。 |
| API-05 | `GET /api/messages/{id}/citations` | `200`。返回引用序号、源文件和定位快照、摘录、来源状态及访问链接。 |
| API-06 | `GET /api/knowledge-bases/{kb_id}/conversations` | `200`。支持 `offset` 和 `limit`，返回 `items,next_offset`。 |
| API-07 | `GET /api/conversations/{id}/export` | `200`。返回 Markdown 附件。 |
| API-08 | `GET /api/users/me` | `200`。当前用户 ID、名称和可访问的知识库及库级角色。 |

| 补充接口 | 用途 |
| --- | --- |
| `POST /api/auth/register` | 提交 `username,password`。成功返回 `201`，创建私有知识库，用户随后登录。用户名已存在返回 `409`，输入无效返回 `422`。 |
| `POST /api/auth/logout` | 清除并撤销登录会话。 |
| `GET /api/knowledge-bases` | 返回自己的全部有效库和其他用户公开的库，自己的库排在前面。 |
| `POST /api/knowledge-bases` | 提交 `name` 和可选的 `visibility`，默认 `private`。成功返回 `201` 和知识库详情。 |
| `GET /api/knowledge-bases/{kb_id}` | 返回当前账号可访问的知识库详情。 |
| `PATCH /api/knowledge-bases/{kb_id}` | 仅所有者可修改 `name`、`visibility`，至少提交一项。返回更新后的知识库详情。 |
| `DELETE /api/knowledge-bases/{kb_id}` | 仅所有者可删除。索引繁忙或仍有处理任务时返回 `409`。成功返回 `200`，原文件与索引已清理，相关会话不再可访问。 |
| `GET /api/knowledge-bases/{kb_id}/documents` | 当前库文件列表。 |
| `POST /api/knowledge-bases/{kb_id}/documents/index` | 无需文件 ID，为库内待处理和失败文件逐个排队。 |
| `POST /api/knowledge-bases/{kb_id}/documents/batch-delete` | 提交 `document_ids`，逐项处理。 |
| `GET /api/documents/{id}/download` | 鉴权后返回原文件；PDF 可通过 `#page=N` 定位。 |
| `POST /api/knowledge-bases/{kb_id}/conversations` | 创建会话，可提交标题。 |
| `GET /api/conversations/{id}/messages` | 当前会话的消息列表。可传入当前页的 `kb_id` 核对会话归属，不匹配返回 `404`。 |
| `POST /api/conversations/{id}/messages/stream` | 与 API-04 共用请求和幂等记录。开流前按 HTTP 状态返回错误。开流后通过 `answer` 返回已保存的结果，或通过 `error` 返回 `code`、`message` 和 `retryable`。事件的 `data` 为 JSON。 |

注册用户名去掉首尾空白后须为 1–64 字符，区分大小写。密码须为 8–128 字符，按原样处理。注册成功后的 `data` 为 `null`，参数错误的字段信息在 `other.details`。

知识库详情包含 `id, name, owner_name, role, visibility, document_count, ready_count`。名称去掉首尾空白后为 1–100 字符，同一所有者重名返回 `409`。私密库（`private`）仅所有者可访问。公开库（`public`）的其他登录用户拥有 `viewer` 权限，可以阅读、下载和提问，只有 `owner` 可以管理文件和知识库。旧成员接口已移除。停止共享后，原文、引用、消息、问答及导出接口都会重新检查权限。

上传范围为 PDF、Markdown、TXT，每批上限 20 个，单文件最大 50 MiB。文本要求 UTF-8。内容重复时在已接受项返回 `existing_document_id`。单文件超限记录在 `data.rejected`，整批请求体超出服务器 Nginx 的上限时返回 `413`。只有图像或已损坏的 PDF 可先上传，后台解析后记录失败原因。文件状态为 `pending / processing / ready / failed / deleted`。已可问答文件重新处理期间继续使用旧索引，进度与错误可在 API-03 的 `job` 查看。成功后切换检索片段，历史引用保留生成时的摘录和原文件页码。

会话始终绑定用户和知识库。属于同一共享库的成员可检索相同文档，并保有各自的会话历史。问候等通用问题可直接回答，资料清单使用已鉴权的文件名和状态，两者的 `source_status` 均为 `not_applicable`。资料问答在当前库检索，库中有可问答文件但本轮没有足够依据时返回 `insufficient`。删除原文件后，历史回答引用仍保留当时的摘录。

## 系统管理

登录和 `GET /api/users/me` 返回 `system_role`（`user` 或 `admin`）及 `must_change_password`。待改密账号获取的库列表为空，只能查看本人账号、退出或通过 `POST /api/auth/change-password` 提交 `{"password":"新密码"}`（8 至 128 位，须不同于临时密码）。成功后全部会话失效，需重新登录。

下表路径统一带 `/api/admin` 前缀，需要已完成改密的管理员。列表接受 `q,offset,limit`，返回 `items,total`。写入请求需携带受信的 Origin。

| 方法及路径 | 用途 |
| --- | --- |
| `GET /overview`、`GET /health` | 统计数据和服务状态，日统计按北京时间计算。 |
| `GET /users`、`GET /users/{uid}` | 按角色和状态查询账号或查看详情。 |
| `POST /users`、`POST /users/{uid}/reset-password` | 传用户名开户或重置密码，仅当次返回临时密码。 |
| `PATCH /users/{uid}/status`、`PATCH /users/{uid}/role` | 修改 `status`（active 或 disabled）或 `system_role`。禁用时撤销会话并停止共享。 |
| `GET /knowledge-bases` | 按创建者、库名、可见性和管理状态筛选。 |
| `PATCH /knowledge-bases/{kb_id}/status` | 提交 `status`（suspended 或 active），下架时必须附带 `reason`。恢复后保持私密。 |
| `GET /documents`、`GET /jobs` | 按状态和 `kb_id` 查询，不返回私密文件名、原文或内部错误详情。 |
| `POST /jobs/{job_id}/retry` | 仅重试有效账号下最新失败的任务，成功返回 202 和新任务 ID。 |
| `GET /logs` | 按管理员或对象编号查管理操作记录。 |
