import assert from 'node:assert/strict'
import { it } from 'node:test'
import { ApiError, createClient, describe } from '../src/client.ts'

const item = { jobId: 'a7c52129-5b7e-49c6-967b-57462ae5c74f', name: 'demo.echo', state: 'accepted' }
const traceId = 'ba79069d-9f1f-4379-a99d-b5f9b761be8a'

it('reuses a caller supplied key and reports replay status', async () => {
  const job = { name: item.name }
  const client = createClient('/api/v1/', async (url, init) => {
    assert.equal(url, '/api/v1/jobs')
    assert.equal(init?.method, 'POST')
    assert.deepEqual(init?.headers, { 'Content-Type': 'application/json', 'Idempotency-Key': 'example-key' })
    assert.equal(init?.body, JSON.stringify(job))
    return Response.json(item, { headers: { 'Idempotency-Replayed': 'true', 'X-Trace-Id': traceId } })
  })
  const result = await client.acceptJob(job, 'example-key')
  assert.deepEqual(result, { data: item, traceId, replayed: true })
})

it('omits the first cursor and encodes the next one', async () => {
  const page = { items: [item], nextCursor: null, hasMore: false }
  const urls: string[] = []
  const client = createClient(undefined, async url => {
    urls.push(String(url))
    return Response.json(page)
  })
  assert.deepEqual(await client.listJobs(), page)
  await client.listJobs('next==', 2)
  assert.deepEqual(urls, [
    '/api/v1/jobs?limit=25', '/api/v1/jobs?limit=2&cursor=next%3D%3D',
  ])
})

it('passes cancellation through to fetch', async () => {
  const { signal } = new AbortController()
  const client = createClient('/api/v1', async (url, init) => {
    assert.equal(init?.signal, signal)
    assert.equal(url, '/api/v1/jobs/' + item.jobId)
    return Response.json(item)
  })
  assert.deepEqual(await client.getJob(item.jobId, signal), item)
})

it('retains the API error and trace identifier', async () => {
  const error = { code: 'NOT_FOUND', message: '未找到任务', retryable: false, details: {}, traceId }
  const client = createClient('', async () => Response.json({ error }, { status: 404 }))
  await assert.rejects(client.getJob(item.jobId), { status: 404, info: error })
  assert.ok(describe(new ApiError(404, error)).includes(traceId))
})

for (const [body, status] of [['<html>error</html>', 500], ['{}', 200]] as const) {
  it('does not display malformed response bodies, status ' + status, async () => {
    const client = createClient('', async () => new Response(body, {
      status, headers: { 'X-Trace-Id': traceId },
    }))
    await assert.rejects(client.getJob(item.jobId), {
      status, info: { code: 'INVALID_RESPONSE', traceId, message: '响应格式异常', retryable: false, details: {} },
    })
  })
}
