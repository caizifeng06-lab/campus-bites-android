import { computed, ref, reactive, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { HttpError, ServiceApi } from './api'
import {
  allowed,
  decision,
  describe,
  photoOp,
  reviewable,
  type Account,
  type Boot,
  type Change,
  type Offer,
} from './domain'
import type { Entry, Scenario } from './demo'

export const usesService = __SERVICE__
// Rollup removes this module (including all people, seed records and credits)
// from a connected build; an unavailable API cannot switch data sources.
const fixtures = __SERVICE__ ? undefined : await import('./demo')
export const photos = fixtures?.photos ?? []
function fixture() {
  if (!fixtures) throw Error('当前环境不可用')
  return fixtures
}
const api = __SERVICE__ ? new ServiceApi() : undefined
export function service() {
  if (!api) throw Error('演示环境禁止调用服务')
  return api
}
export const users = ref<Account[]>(usesService ? [] : fixture().makeUsers())
export const actor = ref<Account | null>(usesService ? null : users.value[0])
export const site = ref('粤海'),
  meal = ref(usesService ? '' : '午餐'),
  page = ref('工作台'),
  drawer = ref(''),
  busy = ref(false),
  error = ref(''),
  query = ref(''),
  filter = ref('全部'),
  index = ref(1)
export const limit = 6
export const isAdmin = computed(() => actor.value?.role === 'admin')
export const canEdit = computed(() => !!actor.value && allowed(actor.value, site.value))
export const modalError = ref('')
export const configDrafts = reactive<
  Record<string, { by: string; base: number; settings: Boot; reason: string }>
>({})
const demos = reactive(new Map<string, Scenario>())
const live = ref<Awaited<ReturnType<ServiceApi['load']>>>()
export const summary = computed(() => live.value?.summary)
export const pendingPhotos = computed(() =>
  usesService ? live.value?.pendingPhotos : photosWaiting.value.length,
)
export const managesUsers = computed(() => isAdmin.value || !!actor.value?.permissions?.includes('users'))
let generation = 0
const key = computed(() => site.value + '-' + meal.value)
export const scene = computed(() => {
  if (usesService) throw Error('当前环境不可用')
  if (!demos.has(key.value)) {
    const s = fixture().createDemo(site.value, meal.value)
    const other = [...demos].find(([k]) => k.startsWith(site.value + '-'))?.[1]
    if (other) {
      s.boot = other.boot
      s.windows = other.windows
    }
    demos.set(key.value, s)
  }
  return demos.get(key.value)!
})
export const boot = computed(() => (usesService ? live.value?.boot : scene.value.boot))
export const offers = computed(() => (usesService ? live.value?.offers || [] : scene.value.offers))
export const changes = computed(() => {
  if (!canEdit.value) return []
  if (usesService) return (live.value?.changes || []).filter((x) => x.item.period === meal.value)
  return scene.value.changes.map((x) => ({
    ...x,
    mine: x.author === actor.value?.user,
    canReview: x.result === '待审核' && x.author !== actor.value?.user,
  }))
})
export const pending = computed(() => changes.value.filter((x) => x.result === '待审核'))
export const photosWaiting = computed(() => pending.value.filter((x) => x.operation === photoOp))
export const adminLogs = ref<Entry[]>([])
export function eventsFor(x: Change): Entry[] {
  const event = {
    label: '提交' + x.operation,
    actor: x.author,
    at: x.at,
    target: x.item.name,
    reason: x.proof,
    trace: x.id,
    before: x.old?.status || '无',
    after: '待审核',
    version: x.old?.revision || 0,
  }
  return x.reviewed
    ? [
        {
          ...event,
          actor: x.reviewer,
          label: x.result + ' · ' + x.operation,
          at: x.reviewed,
          reason: x.explanation,
          before: describe(x),
          after: x.result,
          version: x.item.revision,
        },
        event,
      ]
    : [event]
}
export const entries = computed(() =>
  isAdmin.value
    ? adminLogs.value
    : usesService
      ? changes.value.flatMap(eventsFor).sort((a, b) => b.at - a.at)
      : [...demos]
          .filter(([k]) => k.startsWith(site.value + '-'))
          .flatMap(([, s]) => s.records)
          .sort((a, b) => b.at - a.at),
)
export function record(
  label: string,
  target: string,
  before: string,
  after: string,
  reason: string,
  extra: Partial<Entry> = {},
) {
  if (usesService || !actor.value) return
  const logs = isAdmin.value ? adminLogs.value : scene.value.records
  logs.unshift({
    label,
    target,
    before,
    after,
    reason,
    actor: actor.value.user,
    at: fixture().demoNow(),
    trace: crypto.randomUUID().slice(0, 8),
    version: scene.value.boot.catalog_version,
    ...extra,
  })
}
export function show(id: string) {
  modalError.value = ''
  drawer.value = id
}
export function go(name: string) {
  if (isAdmin.value && !['用户权限', '操作日志'].includes(name)) return
  if (!managesUsers.value && name === '用户权限') return
  page.value = name
  filter.value = '全部'
  query.value = ''
  index.value = 1
  show('')
  window.scrollTo(0, 0)
}
watch([query, filter], () => (index.value = 1))
function clear() {
  generation++
  busy.value = false
  live.value = undefined
  error.value = ''
  actor.value = null
  show('')
  query.value = ''
  ElMessageBox.close()
}
export async function signOut() {
  clear()
  if (usesService)
    try {
      await service().logout()
    } catch {
      ElMessage.warning('已清除本地会话，远端退出状态未知')
    }
}
export async function login(name: string, password = '') {
  const a = usesService
    ? await service().login(name, password)
    : users.value.find((u) => u.user === name && u.enabled)
  if (!a || a.role === 'student') throw Error('未获得控制台权限')
  actor.value = a
  site.value = a.scopes[0] || '粤海'
  meal.value = usesService ? '' : '午餐'
  go(a.role === 'admin' ? '用户权限' : '工作台')
  if (usesService) await refresh()
}
export async function refresh(notify = false) {
  show('')
  error.value = ''
  index.value = 1
  if (!usesService) {
    if (notify) ElMessage.success('已刷新模拟视图')
    return
  }
  const nonce = ++generation
  live.value = undefined
  busy.value = true
  try {
    const session = await service().session()
    if (nonce !== generation) return
    if (
      session.uid !== actor.value?.uid ||
      session.authRevision !== actor.value.authRevision ||
      !session.scopes.includes(site.value)
    )
      throw new HttpError(403, 'changed')
    actor.value = { ...actor.value, permissions: session.permissions }
    if (page.value === '用户权限' && !managesUsers.value) go('工作台')
    const snapshot = await service().load(site.value, meal.value)
    if (nonce !== generation) return
    live.value = snapshot
    meal.value = snapshot.period
    if (notify) ElMessage.success('数据已刷新')
  } catch (e) {
    if (nonce !== generation) return
    if (e instanceof HttpError && [401, 403].includes(e.status)) await signOut()
    error.value = (e as Error).message
  } finally {
    if (nonce === generation) busy.value = false
  }
}
export function demoReset() {
  if (usesService) return
  demos.clear()
  adminLogs.value = []
  users.value = fixture().makeUsers()
  Object.keys(configDrafts).forEach((k) => delete configDrafts[k])
  login('林晓')
  location.reload()
}
export async function confirmAction(title: string, summary: string, action: () => Promise<void> | void) {
  if (busy.value) return
  const nonce = generation
  try {
    await ElMessageBox.confirm(summary, title, {
      confirmButtonText: '确认操作',
      cancelButtonText: '取消',
      closeOnClickModal: false,
    })
  } catch {
    return
  }
  if (nonce !== generation || !actor.value || busy.value) return
  busy.value = true
  modalError.value = ''
  try {
    await action()
  } catch (e) {
    if (nonce !== generation && e instanceof HttpError) return
    const msg = (e as Error).message
    if (e instanceof HttpError && e.status === 401) {
      await signOut()
      error.value = msg
    } else if (e instanceof HttpError && [409, 403, 404, 0].includes(e.status)) {
      await refresh()
      ElMessage.warning(msg)
    } else if (drawer.value) modalError.value = msg
    else ElMessage.error(msg)
  } finally {
    busy.value = false
  }
}
export function report(text: string) {
  ElMessage.success((usesService ? '' : '模拟 · ') + text)
}
export async function review(x: Change, ok: boolean, reason: string) {
  if (!actor.value || !reviewable(actor.value, x)) throw Error('无审核权限或不能审核本人申请')
  if (usesService && /[\r\n\t]/.test(reason)) throw Error('请使用单行审核依据')
  if (!usesService && x.old) phone(x.old)
  const session = generation
  const result = usesService
    ? await service().review(x.id, ok, reason)
    : fixture().simulateReview(scene.value, actor.value, x.id, ok, reason)
  if (session !== generation) return
  if (!usesService) {
    const accepted = result.result === '已采纳'
    record(result.result + ' · ' + x.operation, x.item.name, describe(x), result.result, reason, {
      trace: x.id,
      previous: accepted && x.operation === '价格变更' ? x.old || undefined : undefined,
      version: result.item.revision,
    })
  }
  await refresh()
  if (!actor.value) return
  report(decision(result))
}
export async function requestChange(op: string, row: Offer, proof: string, asStudent = false) {
  if (!canEdit.value || !actor.value || !boot.value) throw Error('权限不足')
  if (usesService) {
    if (meal.value !== boot.value.currentPeriod) throw Error('请切换到当前餐次')
    if (asStudent || op === photoOp) throw Error('请使用相应的申请入口')
    const id = crypto.randomUUID(),
      session = generation
    try {
      await service().propose(id, op, proof, row, boot.value.day, meal.value)
    } catch (e) {
      if (session !== generation) return
      if (!(e instanceof HttpError) || e.status !== 0) throw e
      try {
        await service().detail(id)
      } catch {
        throw new HttpError(0, 'unknown')
      }
    }
    if (session !== generation) return
    await refresh()
    if (!actor.value) return
  } else {
    const old = offers.value.find((o) => o.id === row.id) || null
    if (old) phone(old)
    scene.value.propose(op, row, old, proof, asStudent ? '学生' : actor.value.user, fixture().demoNow())
    if (op === photoOp && !row.media) scene.value.records[0].label = '举报错图'
    show('')
  }
  report('申请已提交，等待另一人审核')
}
export const demoPhone = reactive<
  Record<string, { shown: number | null; history: number | null; version: number }>
>({})
export function phone(o: Offer) {
  demoPhone[o.id] ??= { shown: o.price, history: o.price, version: o.revision }
  return demoPhone[o.id]
}
export const periods = computed(() => boot.value?.periods ?? (usesService ? [] : fixture().initial.periods))
