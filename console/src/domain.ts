export type Role = 'maintainer' | 'admin' | 'student'
export type Account = {
  uid?: string
  permissions?: string[]
  authRevision?: number
  user: string
  role: Role
  scopes: string[]
  enabled: boolean
}
export interface Media {
  name?: string
  kind: string
  url: string
  source: string
  license: string
  terms: string
  author: string
  taken?: string
}
export interface Offer {
  id: string
  revision: number
  campus: string
  place: string
  floor: string
  stall: string
  name: string
  spec: string
  tags?: string[]
  knownFree?: string[]
  price: number | null
  status: string
  period: string
  media?: Media | null
  kind?: string
  referencePriceCents?: number | null
  ratingSummary?: { average: number | null; sample: string; count: number }
  placeRatingSummary?: { average: number | null; sample: string; count: number }
  verifiedAt?: number
  expiresAt?: number
  stapleKind?: string
  hasStaple?: boolean | null
  ingredientMode?: 'verify' | 'clear' | 'omit'
  ingredientProof?: string
  stapleDeclaration?: string
  windowId?: string | null
}
export interface Change {
  id: string
  operation: string
  item: Offer
  old: Offer | null
  proof: string
  result: string
  author: string
  explanation: string
  at: number
  reviewed: number
  reviewer: string
  mine?: boolean
  current?: Offer | null
  ingredients?: { mode: string; proof: string; stapleDeclaration?: string }
  baseRevision?: number
  canReview?: boolean
}
export interface Settings {
  budgets: number[]
  defaultBudget: number
  announcement: string
  topN: number
  tags: string[]
  weights: Record<string, number>
}
export interface Boot extends Settings {
  day: string
  allergens?: string[]
  periods: string[]
  currentPeriod: string
  campuses: string[]
  catalog_version: number
  media_version: number
  config_version: number
}
export const price = (v: number | null | undefined) => (v == null ? '待核价' : '¥' + v.toFixed(2))
export const time = (stamp: number) =>
  new Date(stamp).toLocaleTimeString('zh-CN', {
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'Asia/Shanghai',
  })
export const clone = <T>(x: T): T => JSON.parse(JSON.stringify(x))
export const allowed = (a: Account, c: string) => a.enabled && a.role === 'maintainer' && a.scopes.includes(c)
export const reviewable = (a: Account, x: Change) =>
  allowed(a, x.item.campus) && x.canReview === true && x.mine === false && x.result === '待审核'
export function amount(raw: string) {
  return /^(0|[1-9]\d{0,2})(\.\d{1,2})?$/.test(raw.trim()) ? Number(raw) : null
}
export function decision(x: Change) {
  if (x.result === '版本冲突') throw new Error('版本冲突，请刷新目录并重新发起申请')
  if (!['已采纳', '已驳回'].includes(x.result)) throw new Error('结果未确认，请重读申请')
  return x.result
}
export const photoOp = '图片投稿'
export function describe(x: Change) {
  if (x.operation === photoOp) return x.item.media?.kind || '举报下架'
  if (x.operation === '价格变更' || x.operation === '周边纠错')
    return price(x.old?.price) + ' → ' + price(x.item.price)
  if (x.operation === '新增') return '新增 · ' + price(x.item.price)
  return (x.old?.status || '未核实') + ' → ' + x.item.status
}
export function safeLink(s?: string) {
  try {
    const u = new URL(s || '')
    return u.protocol === 'https:' ? u.href : undefined
  } catch {
    return undefined
  }
}
export function reviewType(op: string) {
  if (op === photoOp) return '图片审核'
  if (op === '价格变更' || op === '周边纠错') return '价格纠错'
  if (op === '新增') return '新增菜品'
  if (op.startsWith('窗口')) return '窗口变更'
  return '供应变更'
}
