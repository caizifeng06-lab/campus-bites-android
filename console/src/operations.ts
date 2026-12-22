import { ref, onBeforeUnmount } from 'vue'
import { HttpError, type Batch } from './api'
import {
  actor,
  show,
  drawer,
  modalError,
  confirmAction,
  service,
  signOut,
  error,
  refresh,
  report,
} from './store'

export type Diff = { field: string; before: unknown; after: unknown; unit?: string }
const names: Record<string, string> = {
  approved: '已通过',
  pending: '待审核',
  rejected: '已驳回',
  withdrawn: '已撤回',
  expired: '已过期',
  revoked: '已撤权',
  active: '已启用',
  disabled: '已停用',
  scheduled: '待生效',
  historical: '历史版本',
  create: '新增',
  move: '迁移',
  rename: '更名',
  disable: '停用',
  restore: '恢复',
  approve: '通过',
  reject: '驳回',
  revoke: '撤销授权',
  withdraw: '撤下图片',
  dismiss: '驳回举报',
  hide: '隐藏',
  visible: '已公开',
  hidden: '已隐藏',
  appealed: '已申诉',
  submit: '图片投稿',
  report: '错图举报',
  name: '名称',
  category: '品类',
  parentId: '上级编号',
  nodeType: '类型',
  id: '编号',
  place: '地点',
  floor: '楼层',
  campus: '校区',
  window: '窗口',
  dish: '菜品',
  spec: '规格',
  offer: '供给',
  defaultBudget: '默认预算',
  budgets: '预算档位',
  topN: '推荐数量',
  tags: '标签',
  weights: '推荐权重',
  announcement: '校区公告',
  ttlSeconds: '核实有效期',
  recentDays: '回顾天数',
  feedbackThreshold: '反馈门槛',
  reviewWeightPercent: '评价权重',
  reviewTrendDays: '评价趋势天数',
  'venue-changes': '目录变更',
  config: '运营配置',
  users: '用户授权',
  media: '图片管理',
  changes: '纠错记录',
  audit: '反向申请',
}
export const label = (s: string) => names[s] || s
export const when = (s?: number | null) =>
  !s ? '—' : new Date(s * 1000).toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' })
export function display(v: unknown): string {
  if (v === null || v === undefined || v === '') return '—'
  if (typeof v === 'boolean') return v ? '是' : '否'
  if (Array.isArray(v)) return v.map(display).join('、')
  if (typeof v === 'object')
    return Object.entries(v)
      .map(([k, x]) => label(k) + ' ' + display(x))
      .join(' / ')
  return typeof v === 'string' ? label(v) : String(v)
}

// Retry only commands with server-side deduplication. Both attempts reuse
// the same request body and stay in the original session.
export async function confirmedWrite<T>(send: () => Promise<T>) {
  const session = actor.value
  try {
    return await send()
  } catch (e) {
    if (!session || session !== actor.value || !(e instanceof HttpError) || e.status !== 0) throw e
    try {
      return await send()
    } catch (retryError) {
      if (retryError instanceof HttpError && retryError.status === 0)
        throw new Error('结果未确认，请保持内容不变再次提交，或关闭后刷新核对')
      throw retryError
    }
  }
}

// Scope is tied to the mounted panel. A refresh, role change or logout destroys
// it, so neither late reads nor an old confirmation may change another session.
export function usePanel<T>() {
  const rows = ref<T[]>([]),
    total = ref<number>(),
    cursors = ref<string[]>(['']),
    next = ref('')
  const loading = ref(false),
    failure = ref(''),
    reason = ref('')
  let seq = 0,
    alive = true,
    retry: { signature: string; id: string } | undefined
  onBeforeUnmount(() => {
    alive = false
    seq++
    retry = undefined
  })
  function close() {
    show('')
    reason.value = ''
  }
  function start(title: string) {
    reason.value = ''
    show(title)
  }
  async function run<U>(request: () => Promise<U>, apply: (result: U) => void) {
    const token = ++seq
    loading.value = true
    failure.value = ''
    modalError.value = ''
    try {
      const result = await request()
      if (alive && token === seq) apply(result)
    } catch (e) {
      if (!alive || token !== seq) return
      const msg = (e as Error).message
      if (e instanceof HttpError && e.status === 401) {
        await signOut()
        error.value = msg
        return
      }
      if (e instanceof HttpError && [403, 404, 409].includes(e.status)) {
        close()
        rows.value = []
        failure.value = msg
      } else if (drawer.value) modalError.value = msg
      else failure.value = msg
    } finally {
      if (token === seq) loading.value = false
    }
  }
  function list(path: string, params: Record<string, string>, direction = 0) {
    close()
    if (!direction) cursors.value = ['']
    if (direction > 0 && next.value) cursors.value.push(next.value)
    if (direction < 0 && cursors.value.length > 1) cursors.value.pop()
    const cursor = cursors.value.at(-1)
    rows.value = []
    total.value = undefined
    next.value = ''
    return run(
      () => service().admin<Batch<T>>(path, { ...params, limit: '10', ...(cursor ? { cursor } : {}) }),
      (r) => {
        rows.value = r.items as typeof rows.value
        total.value = r.total
        next.value = r.nextCursor || r.next || ''
      },
    )
  }
  function submit(
    title: string,
    caption: string,
    path: string,
    data: Record<string, unknown>,
    success: string,
  ) {
    const why = reason.value.trim()
    if (!why || /[\t\r\n]/.test(why)) {
      modalError.value = '请填写单行处理理由'
      return
    }
    const body = { ...data, reason: why }
    const signature = JSON.stringify([path, body])
    if (retry?.signature !== signature) retry = { signature, id: crypto.randomUUID() }
    const requestId = retry.id
    return confirmAction(title, caption, async () => {
      if (!alive || !actor.value) return
      const send = () =>
        service().admin<{ traceId?: string; id?: string; replay?: boolean }>(path, {}, { ...body, requestId })
      const response = await confirmedWrite(send)
      if (!alive) return
      if (
        response.traceId !== requestId &&
        !(path.startsWith('config/') && response.id && response.traceId) &&
        !(path.startsWith('reviews/') && response.id === path.split('/')[1])
      )
        throw new HttpError(0, 'unconfirmed')
      await refresh()
      if (actor.value) report(success)
    })
  }
  return { rows, total, cursors, next, loading, failure, reason, close, start, run, list, submit }
}
