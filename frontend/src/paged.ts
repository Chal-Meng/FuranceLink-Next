import { ref, shallowRef, onUnmounted } from 'vue'
import { describe } from './client'

export function usePage<T>(
  query: (cursor: string) => Promise<{ items: T[]; nextCursor: string | null; hasMore: boolean }>,
) {
  const pending = ref(false),
    error = ref(''),
    rows = shallowRef<T[]>([]),
    more = ref(false),
    page = ref(1)
  let seq = 0
  const cursors = ['']
  async function load(target = 1) {
    if (!Number.isInteger(target) || target < 1 || target > cursors.length) return
    const key = ++seq
    error.value = ''
    pending.value = true
    rows.value = []
    more.value = false
    try {
      const result = await query(cursors[target - 1])
      if (key !== seq) return
      rows.value = result.items
      page.value = target
      more.value = result.hasMore && !!result.nextCursor
      cursors.length = target
      if (more.value && result.nextCursor) cursors.push(result.nextCursor)
    } catch (e) {
      if (key === seq) error.value = describe(e)
    } finally {
      if (key === seq) pending.value = false
    }
  }
  onUnmounted(() => {
    seq++
  })
  void load()
  return { rows, page, pending, error, more, load }
}
