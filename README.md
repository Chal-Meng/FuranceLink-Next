# FuranceLink-Next

一组可以直接运行的 Flask 接口和 Vue 3 客户端组件。示例服务受理任务、生成回执，支持重试、按标识查询和分页。`accepted` 只表示已登记，示例没有任务执行器。

- [OpenAPI 3.1 契约](contracts/openapi.yaml) 定义请求、响应、错误和示例。
- [后端接口](backend/ports.py) 定义可替换的回执存储和审计写入器。[应用工厂](backend/app.py) 负责装配和 HTTP 路由。
- [前端客户端](frontend/src/client.ts) 封装 Fetch 调用。Vue 组合函数与 Quasar 组件从 [src/index.ts](frontend/src/index.ts) 导出。

## 在本地运行

使用 Python 3.11 或更新版本。在项目根目录打开 PowerShell 并运行以下命令。

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m interface_kit.app
```

在另一个 PowerShell 窗口运行以下示例。用相同的请求内容和幂等键重试，服务会返回同一条回执。

```powershell
$url = 'http://127.0.0.1:8000/api/v1/jobs'
$params = @{
  Uri = $url
  Method = 'Post'
  Headers = @{ 'Idempotency-Key' = 'example-01' }
  ContentType = 'application/json'
  Body = '{"name":"demo.echo","parameters":{"message":"hello"}}'
}
$job = Invoke-RestMethod @params
Invoke-RestMethod @params
Invoke-RestMethod -Uri "$url/$($job.jobId)"
Invoke-RestMethod -Uri "$($url)?limit=10"
```

| 操作 | 约定 |
| --- | --- |
| `POST /api/v1/jobs` | 首次返回 201，重试返回 200 和 `Idempotency-Replayed: true`。相同键对应不同内容时返回 409。 |
| `GET /api/v1/jobs/{jobId}` | 查询一条回执。不存在时返回 404。 |
| `GET /api/v1/jobs` | 按受理顺序返回 `items`。每页 1 至 100 条，默认 25。下一页用 `cursor` 传回 `nextCursor`。 |
| 错误 | 读取 `error.code` 和 `error.message`。`error.traceId` 与响应头 `X-Trace-Id` 一致。 |

请求体上限为 1 MiB。服务按键名排序后计算 JSON 摘要，忽略空白和对象字段顺序。重试时请保留原有字段。省略 `parameters` 和显式传入空对象会产生不同摘要。

默认的 SQLite 存储位于内存，重启后清空。它只保存回执、序号和摘要。调用 `create_app(store=..., audit_writer=..., cursor_key=...)` 可以替换存储、接收审计事件和设置游标签名密钥。使用文件存储时，由调用方在应用退出时关闭 `SQLiteJobStore` 连接。跨重启使用游标需同时持久化存储和签名密钥。审计失败时最多暂存 1000 条事件，下一次写入时重试。

示例使用单一幂等键空间且没有用户认证。仅在本机用示例数据调试。多用户部署需补充身份认证、权限校验、数据隔离和各自的幂等键空间。

## 前端集成

前端目录是供现有 Vue 3 项目引用的源码，包含 Fetch 客户端、分页组合函数 `usePage`、`Pager` 和 `EmptyState` 两个 Quasar 组件。组件依赖宿主的 Quasar 配置、样式和 Material Icons 字体。默认 API 地址为同源的 `/api/v1`，开发时可用宿主的代理转发到本地 Flask 服务。

```ts
import { createClient } from './src/client'

const api = createClient()
const key = crypto.randomUUID()
const job = { name: 'demo.echo', parameters: { message: 'hello' } }
const { data, replayed, traceId } = await api.acceptJob(job, key)
const receipt = await api.getJob(data.jobId)
const firstPage = await api.listJobs('', 10)
```

在 Vue 组件的 `setup` 中调用 `usePage(cursor => api.listJobs(cursor, 10))` 即可加载第一页。将返回的 `page`、`more`、`pending` 分别绑定到 `Pager` 的同名页码、下一页标志和 `loading` 属性。用 `load(page - 1)` 和 `load(page + 1)` 处理翻页事件。

## 验证和维护

在后端目录执行以下命令。修改契约后，先运行 `python -m tools.generate_types` 更新 TypeScript 类型，使用上文安装了开发依赖的解释器。

```powershell
.\.venv\Scripts\python.exe -m tools.generate_types --check
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest -W error -q
```

前端使用 Node.js 24 和 pnpm。在 `frontend` 目录执行以下命令。

```powershell
pnpm install --frozen-lockfile
pnpm run typecheck
pnpm run test
```

项目用 `.gitignore` 显式列出允许跟踪的文件。增加源码或测试时，请同时检查文件内容并更新清单。
