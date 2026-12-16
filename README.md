# FuranceLink-Next

**面向共享实验室的设备管理与安全协同框架**

[平台场景](#平台场景) · [接口架构](#接口架构) · [快速开始](#快速开始) · [前端集成](#前端集成) · [OpenAPI 契约](contracts/openapi.yaml)

新设备上线时，管理工作台需要知道它提供哪些能力。安全报警触发后，值班人员需要查清何时触发、谁已确认、处置进展如何。把这些信息组织在统一的接口下，团队就能在同一平台管理不同厂商的设备，追溯每一次操作。

项目以 **OpenAPI 3.1** 定义请求与回执，用 **Flask** 实现任务受理，提供 **Vue 3 + Quasar** 客户端和组件。即使尚未连接硬件，团队也可以先验证一次操作如何提交、网络中断后如何重试，以及事后如何追溯。

## 平台场景

以下场景由平台团队结合现场系统实现。右栏列出当前版本可直接复用的接口和组件。

| 场景 | 平台集成目标 | 当前可复用的能力 |
| --- | --- | --- |
| **多设备管理** | 在同一工作台按区域和能力组织设备，集中查看状态与操作记录 | [回执查询](frontend/src/client.ts)、[游标分页](frontend/src/paged.ts)、[翻页组件](frontend/src/Pager.vue) |
| **动态接入** | 由适配器登记可用能力，上下线时同步更新操作台，减少新增设备时的界面改动 | [请求契约](contracts/openapi.yaml)、[TypeScript 类型生成](backend/tools/generate_types.py) |
| **安全报警** | 将报警来源、级别、确认人和处置结果串成一条可追溯的时间线 | [请求追踪](backend/app.py)、[审计事件与失败重试](backend/audit.py) |
| **急停状态联动** | 在操作台呈现现场安全系统上报的急停状态，关联触发、确认与复位记录，供事后复核 | [审计写入接口](backend/ports.py)、[结构化错误响应](backend/errors.py) |

> [!IMPORTANT]
> 当前版本仅登记请求并签发回执，未实现硬件驱动、自动发现、报警判定或急停控制。`accepted` 仅表示服务已受理请求，不能用来判定设备已执行动作或已安全停机。

## 接口架构

```mermaid
flowchart LR
    Spec["OpenAPI 3.1"] -.->|生成类型| Client["TypeScript 客户端"]
    UI["Vue 3 · Quasar"] --> Client
    Client -->|提交与查询| API["Flask 接口"]
    API -->|原子登记与查询| Store["JobStore · SQLite"]
    API -.->|受理与重试事件| Audit["AuditWriter · 可选"]
```

以工作台提交一次目录刷新请求为例。如果服务已经登记请求，但响应在途中丢失，客户端可以用原来的幂等键重试。服务返回已有回执，两次 HTTP 请求仍可分别追踪。

| 标识 | 作用 | 同一操作重试时 |
| --- | --- | --- |
| `Idempotency-Key` | 由客户端为一次逻辑操作生成 | 沿用原键。请求内容不同会返回 `409` |
| `jobId` | 由服务端生成，用于查询回执 | 保持不变 |
| `X-Trace-Id` | 标识一次 HTTP 请求，可关联错误和审计事件 | 每次请求单独生成 |

## 快速开始

### 启动本地服务

需要 Python 3.11 或更高版本。在仓库根目录打开 PowerShell。

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m interface_kit.app
```

### 验证重试只生成一条回执

另开一个 PowerShell 窗口。`demo.catalog.refresh` 是示例任务名，只用于演示受理流程。

```powershell
$url = 'http://127.0.0.1:8000/api/v1/jobs'
$params = @{
  Uri = $url
  Method = 'Post'
  Headers = @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() }
  ContentType = 'application/json'
  Body = '{"name":"demo.catalog.refresh","parameters":{"group":"A"}}'
}
$first = Invoke-WebRequest @params -UseBasicParsing
$retry = Invoke-WebRequest @params -UseBasicParsing
$receipt = $first.Content | ConvertFrom-Json

$first.StatusCode                                         # 201
$retry.StatusCode                                         # 200
$retry.Headers['Idempotency-Replayed']                     # true
$receipt.jobId -eq ($retry.Content | ConvertFrom-Json).jobId # True

Invoke-RestMethod -Uri "$url/$($receipt.jobId)"
Invoke-RestMethod -Uri "$($url)?limit=10"
```

### HTTP 接口

| 方法与路径 | 行为 |
| --- | --- |
| `POST /api/v1/jobs` | 提交任务名和可选参数。首次受理返回 `201`，相同请求重试返回 `200` 和 `Idempotency-Replayed: true`。 |
| `GET /api/v1/jobs/{jobId}` | 查询一条回执。不存在时返回 `404`。 |
| `GET /api/v1/jobs` | 按受理顺序分页。`limit` 默认 25，范围 1 至 100。下一页将 `nextCursor` 作为 `cursor` 传回。 |

服务接受最大 1 MiB 的 UTF-8 JSON。计算请求摘要时忽略空白和对象字段顺序，省略 `parameters` 与显式传入空对象会产生不同摘要。请求失败时，可通过 `error.code` 判断原因，用 `error.traceId` 定位这次调用。

## 前端集成

[前端源码](frontend/src/index.ts) 可集成到现有 Vue 3 应用中。客户端默认请求同源的 `/api/v1`，本地开发时可由宿主项目代理至 `http://127.0.0.1:8000`。

```ts
import { createClient } from './src/client'

const api = createClient()
const key = crypto.randomUUID()
const job = { name: 'demo.catalog.refresh', parameters: { group: 'A' } }
const { data, replayed, traceId } = await api.acceptJob(job, key)
const receipt = await api.getJob(data.jobId)
const firstPage = await api.listJobs('', 10)
```

在 Vue 组件的 `setup` 中调用 `usePage(cursor => api.listJobs(cursor, 10))` 即可加载第一页。将 `page`、`more`、`pending` 分别绑定到 `Pager` 的 `page`、`more`、`loading` 属性，再用 `load(page - 1)` 和 `load(page + 1)` 处理翻页事件。`EmptyState` 提供加载与空列表视图。组件使用宿主的 Quasar 配置、样式和 Material Icons 字体。

## 存储与审计

通过 [`create_app`](backend/app.py) 注入 [`JobStore` 和 `AuditWriter`](backend/ports.py)，可以独立替换回执存储和审计服务。

- **回执存储** 默认使用内存 SQLite，重启后清空。存储内容包括回执、序号和摘要，不保存原始参数。使用文件存储时，由调用方在应用退出时关闭 `SQLiteJobStore` 连接。
- **签名游标** 跨重启复用游标时，需要持久化存储，并为 `cursor_key` 提供同一份至少 32 字节的密钥。
- **审计写入** 配置写入器后，服务记录首次受理和重试事件。写入失败时最多在内存中暂存 1000 条，下次写入时重试。

示例服务使用单一幂等键空间，未启用用户认证。请仅在本机使用示例数据。多用户部署前需补充身份认证、权限校验、数据隔离和独立的幂等键空间。

## 开发与验证

在 `backend` 目录执行契约同步检查、代码检查和测试。修改契约后，先运行 `.\.venv\Scripts\python.exe -m tools.generate_types` 更新 TypeScript 类型。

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

[`.gitignore`](.gitignore) 显式列出了允许跟踪的文件。增加源码或测试时，请检查文件内容并同步更新清单。
