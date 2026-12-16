import type { ErrorInfo, JobPage, JobRequest, Receipt } from './types/contracts'

export class ApiError extends Error {
  readonly status: number
  readonly info: ErrorInfo

  constructor(status: number, info: ErrorInfo) {
    super(info.message)
    this.name = 'ApiError'
    this.status = status
    this.info = info
  }
}

export function describe(error: unknown): string {
  if (error instanceof ApiError && error.info.traceId) {
    return `${error.message}（请求 ${error.info.traceId}）`
  }
  return error instanceof Error ? error.message : '请求失败'
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isReceipt(value: unknown): value is Receipt {
  return isRecord(value) && typeof value.jobId === 'string' &&
    typeof value.name === 'string' && value.state === 'accepted'
}

function isPage(value: unknown): value is JobPage {
  return isRecord(value) && Array.isArray(value.items) && value.items.every(isReceipt) &&
    (value.hasMore === false ? value.nextCursor === null :
      value.hasMore === true && typeof value.nextCursor === 'string' && value.nextCursor.length > 0)
}

function isError(value: unknown): value is ErrorInfo {
  return isRecord(value) && typeof value.message === 'string' && typeof value.code === 'string' &&
    typeof value.retryable === 'boolean' && typeof value.traceId === 'string' && isRecord(value.details)
}

export function createClient(base = '/api/v1', send: typeof fetch = fetch) {
  const jobs = base.replace(/\/+$/, '') + '/jobs'

  async function request<T>(url: string, valid: (value: unknown) => value is T, init: RequestInit) {
    const response = await send(url, init)
    const traceId = response.headers.get('X-Trace-Id') ?? ''
    const invalid = () => new ApiError(response.status, {
      code: 'INVALID_RESPONSE', message: '响应格式异常', retryable: false, traceId, details: {},
    })
    let body: unknown
    try {
      body = await response.json()
    } catch (error) {
      if (error instanceof SyntaxError) throw invalid()
      throw error
    }
    if (!response.ok) {
      if (isRecord(body) && isError(body.error)) throw new ApiError(response.status, body.error)
      throw invalid()
    }
    if (!valid(body)) throw invalid()
    return { data: body, traceId, headers: response.headers }
  }

  return {
    async acceptJob(job: JobRequest, key: string, signal?: AbortSignal) {
      const { data, traceId, headers } = await request(jobs, isReceipt, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
        body: JSON.stringify(job), signal,
      })
      return { data, traceId, replayed: headers.get('Idempotency-Replayed') === 'true' }
    },
    async getJob(jobId: string, signal?: AbortSignal) {
      const { data } = await request(jobs + '/' + encodeURIComponent(jobId), isReceipt, { signal })
      return data
    },
    async listJobs(cursor = '', limit = 25, signal?: AbortSignal) {
      const query = new URLSearchParams({ limit: String(limit) })
      if (cursor) query.set('cursor', cursor)
      const { data } = await request(jobs + '?' + query, isPage, { signal })
      return data
    },
  }
}
