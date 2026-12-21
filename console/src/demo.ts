// Ephemeral scenarios for UI review only. Never used as a fallback for API failures.
import { reactive } from 'vue'
import credits from './credits.json'
import { clone, reviewable, photoOp, type Account, type Boot, type Change, type Offer } from './domain'
export const photos = Object.values(credits)
export const initial: Boot = {
  day: '2026-12-21',
  currentPeriod: '午餐',
  periods: ['早餐', '午餐', '晚餐', '夜宵'],
  campuses: ['粤海', '丽湖'],
  catalog_version: 128,
  config_version: 6,
  media_version: 18,
  budgets: [10, 12, 15, 18, 20, 25, 30, 40],
  defaultBudget: 15,
  topN: 3,
  weights: { favorite: 2, recent: -2, lessOil: 6 },
  tags: ['清淡', '家常', '香辣', '少油', '不辣'],
  announcement: '午餐供应情况请以窗口公示为准。',
}
export const sampleTime = Date.parse('2026-12-21T12:20:00+08:00')
const started = Date.now()
export const demoNow = () => sampleTime + (Date.now() - started)
export interface Entry {
  label: string
  target: string
  reason: string
  at: number
  actor: string
  trace: string
  before: string
  after: string
  version: number
  previous?: Offer
  priorConfig?: Boot
}
export interface Place {
  campus: string
  place: string
  floor: string
  stall: string
  windowId: string
}
export function makeUsers(): Account[] {
  return [
    { user: '林晓', role: 'maintainer', scopes: ['粤海', '丽湖'], enabled: true },
    { user: '周宁', role: 'maintainer', scopes: ['粤海'], enabled: true },
    { user: '陈悦', role: 'admin', scopes: [], enabled: true },
    { user: '学生 018', role: 'student', scopes: [], enabled: true },
    { user: '学生 026', role: 'student', scopes: [], enabled: false },
  ]
}
export function places(campus: string): Place[] {
  const names =
    campus === '粤海' ? ['听山餐厅', '南区餐厅', '小西南餐厅', '实验餐厅'] : ['荔园餐厅', '采葛餐厅']
  return names.flatMap((place, n) =>
    Array.from({ length: 4 }, (_, i) => ({
      campus,
      place,
      floor: i < 2 ? '一楼' : '二楼',
      stall: '0' + (i + 1) + ' 号窗口',
      windowId: campus + '-' + n + i,
    })),
  )
}
export function createDemo(campus: string, period: string) {
  const windows = places(campus)
  const offers: Offer[] = []
  const total = windows.length * (period === '午餐' ? 8 : period === '晚餐' ? 6 : 3)
  for (let i = 0; i < total; i++) {
    const w = windows[(i * 5) % windows.length]
    const photo = photos[(i + Math.floor(i / windows.length)) % photos.length]
    const price = [12, 15, 16, 8, 10, 9, 13, 14, 18, 6, 11, 7][i % 12]
    const status = i < 6 || i % 8 > 2 ? '供应' : i % 8 === 0 ? '售罄' : i % 8 === 1 ? '待核实' : '暂停供应'
    offers.push({
      ...w,
      id: campus + '-' + period + '-' + i,
      revision: 103 - (i % 37),
      period,
      status,
      name: photo.name,
      spec: i < windows.length * 4 ? '标准份' : '小份',
      price,
      media: i % 9 === 7 ? null : photo,
    })
  }
  const changes = reactive<Change[]>([])
  const records = reactive<Entry[]>([])
  const propose = (
    operation: string,
    item: Offer,
    old: Offer | null,
    proof: string,
    actor: string,
    at: number,
  ) => {
    const change: Change = {
      id: 'CB-' + campus + '-' + period + '-' + (2401 + changes.length),
      operation,
      item: clone(item),
      old: clone(old),
      proof,
      author: actor,
      at,
      reviewed: 0,
      result: '待审核',
      reviewer: '',
      explanation: '',
      mine: false,
      canReview: true,
    }
    changes.unshift(change)
    records.unshift({
      label: '提交' + operation,
      target: item.name,
      reason: proof,
      at,
      actor,
      trace: change.id,
      before: old?.status || '无',
      after: '待审核',
      version: old?.revision || 0,
    })
    return change
  }
  for (let i = period === '午餐' ? 11 : 5; i >= 0; i--) {
    const old = offers[i],
      item = clone(old)
    const op = ['价格变更', photoOp, '暂停供应', '价格变更', '核实供应', photoOp][i % 6]
    let proof = '当餐窗口价牌已更新，原价 ' + old.price + ' 元，请核实。'
    if (op === '价格变更') item.price = old.price! + 2
    else if (op === photoOp) {
      item.media = photos[i % photos.length]
      proof = '申请补充同款参考图片，来源和署名见附件。'
      old.media = null
    } else {
      if (op === '核实供应') old.status = '待核实'
      item.status = op === '核实供应' ? '供应' : '暂停供应'
      proof = op === '核实供应' ? '已核对当餐菜单、窗口与价签。' : '窗口已贴出当餐暂停供应告示。'
    }
    propose(
      op,
      item,
      old,
      proof,
      i === 4 ? '周宁' : '学生',
      sampleTime - [2, 8, 15, 23, 36, 47, 55, 62, 67, 78, 81, 90][i] * 60000,
    )
  }
  const boot = clone(initial)
  const activity: Entry[] = ['采纳价格纠错', '核实当餐供应', '驳回图片投稿', '重新供应'].map((label, i) => ({
    label,
    target: offers[i + 12].name,
    reason: ['已核对窗口价牌', '窗口公示已确认', '授权信息不完整', '窗口恢复供应'][i],
    at: sampleTime - (5 + i * 13) * 60000,
    actor: i % 2 ? '周宁' : '林晓',
    trace: 'CB-' + period + '-' + (2399 - i),
    before: ['¥10.00', '待核实', '待审核', '暂停供应'][i],
    after: ['¥12.00', '供应', '已驳回', '供应'][i],
    version: 128 - i,
  }))
  records.push(...activity)
  records.sort((a, b) => b.at - a.at)
  return { windows, offers, boot, changes, records, propose }
}
export type Scenario = ReturnType<typeof createDemo>
export function simulateReview(s: Scenario, actor: Account, id: string, ok: boolean, reason: string) {
  const x = s.changes.find((q) => q.id === id)
  if (!x || !reason.trim() || reason.length > 160 || !reviewable(actor, x) || actor.user === x.author)
    throw Error('没有权限、申请已处理或未填写有效依据')
  const prev = s.offers.find((o) => o.id === x.item.id)
  const stale = (prev?.revision ?? 0) !== (x.old?.revision ?? 0)
  x.reviewed = demoNow()
  x.reviewer = actor.user
  x.explanation = reason
  x.canReview = false
  x.result = !ok ? '已驳回' : stale ? '版本冲突' : '已采纳'
  if (x.result === '已采纳') {
    if (x.operation === photoOp) s.boot.media_version++
    x.item.revision = ++s.boot.catalog_version
    if (x.operation.startsWith('窗口')) {
      for (const row of s.offers.filter((o) => o.windowId === x.item.windowId)) {
        row.status = x.operation === '窗口复业' ? '待核实' : x.operation
        row.revision = x.item.revision
      }
    } else if (prev) Object.assign(prev, clone(x.item))
    else s.offers.unshift(clone(x.item))
  }
  return x
}
