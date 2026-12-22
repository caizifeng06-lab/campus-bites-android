<script setup lang="ts">
import { ref, computed } from 'vue'
import { ElDrawer } from 'element-plus'
import { HttpError, type Summary, type Batch } from './api'
import { usePanel, label, when, type Diff } from './operations'
import {
  confirmAction,
  refresh,
  report,
  site,
  boot,
  actor,
  drawer,
  busy,
  modalError,
  service,
  page,
  summary,
  meal,
  filter,
  offers,
} from './store'
import { type Change, price, clone } from './domain'
import ChangeDiff from './ChangeDiff.vue'

// Read models are scoped by the route. Only fields required by the selected task are displayed.
interface Venue {
  id: string
  nodeType: string
  name: string
  disabled: boolean
  state: string
  parentId: string
  ambiguous: boolean
  retired: boolean
  revision: number
}
interface Line extends Venue {
  base: number
  uid: string
  enabled: boolean
  scopes: string[]
  role: string
  at: number
  traceId: string
  operation: string
  resource: string
  result: string
  reason: string
  nodeId: string
  action: string
  affectedOffers: number
  affectedWindows: number
  requiresVerification: boolean
  withdrawMedia: boolean
  warnings: string[]
  diff: Diff[]
  canReview: boolean
  stale: boolean
  explanation: string
  offerId: string
  assetRevision: number
  actions: string[]
  status: string
  stall: string
  spec: string
  place: string
  validUntil: number
  target: { name: string; kind: string; branchHint?: string }
  comment: string
  stars: number
  appeal: string
  targetType: string
  targetId: string
  category: string
  count: number
  reviewState: string
}
interface Grant {
  mine: boolean
  reason: string
  photo?: { author: string; validUntil: number; license: string; jpeg?: string; variants?: string[] }
  currentMedia?: { url: string }
}
const { rows, total, cursors, next, loading, failure, reason, start, run, list, submit, close } =
  usePanel<Line>()
const titles: Record<string, string[]> = {
  用户权限: ['所有账号', '维护者', '学生', '已停用'],
  操作日志: ['全部记录', '纠错记录', '目录变更', '图片管理', '运营配置', '用户授权'],
  评价审核: ['待处理评价', '举报记录'],
  目录层级: ['校区目录', '变更申请'],
}
const logs: Record<string, string> = {
  纠错记录: 'changes',
  目录变更: 'venue-changes',
  图片管理: 'media',
  运营配置: 'config',
  用户授权: 'users',
}
const tabs = titles[page.value] || [],
  tab = ref(tabs[0])
const path = ref<Venue[]>([]),
  currentNode = computed(() => path.value.at(-1))
const levels = ['place', 'floor', 'window', 'dish', 'spec', 'offer']
const level = computed(() => levels[path.value.length])
const place = ref(summary.value?.heat.placeId),
  heat = ref(summary.value?.heat)
const term = ref('')
const selected = ref<Line>(),
  grant = ref<Grant>(),
  change = ref<Change>()

const previews = ref<string[]>([])
const moveParents = ref<Venue[]>([])
const proposal = ref<{
  campus: string
  nodeType: string
  nodeId?: string
  parentId?: string
  action: string
  base: number
  name?: string
}>()
const preview = ref<Line>()
const buttons = computed(() => {
  const x = selected.value
  if (!x) return []
  if (drawer.value === '授权范围') return ['保存授权']
  if (drawer.value === '目录预览') return ['提交变更']
  if (drawer.value === '目录申请') return x.canReview ? (x.stale ? ['驳回'] : ['驳回', '同意变更']) : []
  if (drawer.value === '图片处理' && grant.value?.mine) {
    if (x.state === 'pending') return ['撤回本人申请']
    if (x.operation === 'submit' && x.state === 'approved') return ['撤销本人授权']
  }
  if (drawer.value === '评价处理' || drawer.value === '图片处理') return x.actions
  if (
    drawer.value === '操作详情' &&
    change.value?.result === '已采纳' &&
    change.value.operation === '价格变更' &&
    change.value.current &&
    change.value.old?.price != null &&
    change.value.current.revision === change.value.item.revision
  )
    return ['申请回退']
  return []
})
function load(direction = 0) {
  const scope = { campus: site.value }
  switch (page.value) {
    case '用户权限':
      return list(
        'users',
        {
          ...(term.value ? { q: term.value.trim() } : {}),
          ...(tab.value === '维护者'
            ? { role: 'maintainer' }
            : tab.value === '学生'
              ? { role: 'student' }
              : tab.value === '已停用'
                ? { enabled: 'false' }
                : {}),
        },
        direction,
      )
    case '评价审核':
      return list(tab.value === '举报记录' ? 'review-reports' : 'reviews/queue', scope, direction)
    case '操作日志':
      return list(
        'audit',
        {
          ...scope,
          ...(term.value ? { traceId: term.value.trim() } : {}),
          ...(logs[tab.value] ? { resource: logs[tab.value] } : {}),
        },
        direction,
      )
    case '图片管理':
      return list(
        'media',
        { ...scope, ...(filter.value === '待审核' ? { status: 'pending' } : {}) },
        direction,
      )
    case '窗口热度':
      heat.value = undefined
      return run(
        () =>
          service().admin<Summary>('summary', {
            ...scope,
            period: meal.value,
            ...(place.value ? { placeId: place.value } : {}),
          }),
        (r) => {
          heat.value = r.heat
        },
      )
    case '目录层级':
      if (tab.value === '变更申请') return list('venue-changes', scope, direction)
      return list(
        'venues',
        {
          ...scope,
          catalog_version: String(boot.value!.catalog_version),
          nodeType: level.value,
          ...(currentNode.value ? { parentId: currentNode.value.id } : {}),
        },
        direction,
      )
  }
}
load()
function choose(tabName: string) {
  tab.value = tabName
  term.value = ''
  load()
}
function visit(i: number, node?: Venue) {
  path.value = path.value.slice(0, i)
  if (node) path.value.push(node)
  load()
}
function inspect(x: Line) {
  selected.value = clone(x)
  grant.value = undefined
  change.value = undefined
  previews.value = []
  switch (page.value) {
    case '用户权限':
      return start('授权范围')
    case '目录层级':
      preview.value = x
      return start('目录申请')
    case '评价审核':
      return start('评价处理')
    case '操作日志':
      if (x.resource !== 'changes') return start('操作详情')
      return run(
        () => service().detail(x.id),
        (v) => {
          change.value = v
          start('操作详情')
        },
      )
    case '图片管理':
      if (!x.actions.length && !['pending', 'approved'].includes(x.state)) return start('图片处理')
      return run(
        async () => {
          const g = await service()
            .admin<Grant>('media-changes/' + x.id)
            .catch((e) => {
              if (!x.actions.length && e instanceof HttpError && e.status === 404) return undefined
              throw e
            })
          if (!g) return { g, images: [] as string[] }
          const images: string[] = []
          if (g.photo?.jpeg)
            images.push(
              ...[g.photo.jpeg, ...(g.photo.variants || [])].map((raw) => 'data:image/jpeg;base64,' + raw),
            )
          if (g.currentMedia && /^\/v2\/media\/[\w-]+\/\d+\/[a-f0-9]{64}$/.test(g.currentMedia.url))
            images.push('/_lab' + g.currentMedia.url)
          try {
            await Promise.all(
              images.map((src) => {
                const image = new Image()
                image.src = src
                return image.decode()
              }),
            )
          } catch {
            images.splice(0)
          }
          return { g, images }
        },
        ({ g, images }) => {
          grant.value = g
          previews.value = images
          start('图片处理')
        },
      )
  }
}
async function parents(type: string) {
  const items: Venue[] = []
  let cursor = ''
  do {
    const r: Batch<Venue> = await service().admin('venues', {
      campus: site.value,
      nodeType: type,
      catalog_version: String(boot.value!.catalog_version),
      limit: '100',
      ...(cursor ? { cursor } : {}),
    })
    items.push(...r.items)
    cursor = r.nextCursor || ''
  } while (cursor)
  return items.filter((p) => !p.ambiguous && p.state === 'active')
}
function propose(action: string, x?: Line) {
  preview.value = undefined
  selected.value = x || ({} as Line)
  proposal.value = {
    campus: site.value,
    base: boot.value!.catalog_version,
    nodeType: level.value,
    action,
    ...(x ? { nodeId: x.id } : { parentId: currentNode.value?.id }),
    ...(action === 'rename' ? { name: x?.name } : {}),
  }
  if (action === 'move')
    return run(
      () => parents(levels[path.value.length - 1]),
      (items) => {
        moveParents.value = items.filter((v) => v.id !== x?.parentId)
        start('目录编辑')
      },
    )
  start('目录编辑')
}
function compare() {
  run(
    () => service().admin<Line>('venue-changes/preview', {}, proposal.value),
    (r) => {
      preview.value = r
      start('目录预览')
    },
  )
}
function perform(action: string) {
  const x = selected.value!
  const title = label(action)
  const write = (route: string, data: Record<string, unknown>, caption: string, success = '已保存') =>
    submit('确认' + title + '？', caption, route, data, success)
  switch (drawer.value) {
    case '授权范围':
      return write(
        'users/' + x.uid + '/access',
        { role: x.role, enabled: x.enabled, base: x.revision, scopes: x.role === 'student' ? [] : x.scopes },
        '保存后，该账号的现有会话将失效。',
      )
    case '目录预览':
      return write('venue-changes', proposal.value!, '提交后需要另一位校区维护者确认。', '已提交目录申请')
    case '目录申请':
      return write(
        'venue-changes/' + x.id + '/review',
        { ok: action === '同意变更', base: x.base },
        '已核对涉及的窗口、供给和图片。',
      )
    case '图片处理':
      if (grant.value?.mine) {
        const why = reason.value.trim()
        if (!why) {
          modalError.value = '请填写处理理由'
          return
        }
        return confirmAction('确认' + title + '？', '原授权将失效，需重新提交才能恢复。', async () => {
          const saved = await service().admin<{ state: string }>(
            'media-changes/' + x.id + '/withdraw',
            {},
            { reason: why },
          )
          if (saved.state !== 'withdrawn') throw new Error('结果未知，请刷新核对')
          await refresh()
          if (actor.value) report('已撤回')
        })
      }
      return write(
        'media/' + x.id + '/actions',
        { base: x.base, assetRevision: x.assetRevision, offerId: x.offerId, action },
        action === 'revoke' ? '撤销此图授权后，所有使用该授权的展示均会受影响。' : x.place + ' · ' + x.name,
      )
    case '评价处理':
      return write(
        'reviews/' + x.id + '/decide',
        { baseRevision: x.revision, action },
        '已核实举报或申诉依据，评分高低不作为隐藏理由。',
      )
    case '操作详情':
      return write(
        'audit/' + x.id + '/revert',
        { base: change.value!.current!.revision, targetVersion: change.value!.baseRevision },
        '提交反向申请，通过复核后恢复原价，已记账目保持不变。',
        '反向申请已提交',
      )
  }
}
function target(x: Line) {
  const o = offers.value.find((v) => v.id === x.targetId)
  return o?.name || x.targetId
}
</script>
<template>
  <section class="card management operations">
    <div class="card-title" v-if="page !== '图片管理'">
      <template v-if="page === '窗口热度'">
        <label
          >食堂<select aria-label="食堂" v-model="place" @change="load()">
            <option v-for="o in summary?.heat.places" :value="o.placeId" :key="o.placeId">
              {{ o.place }}
            </option>
          </select></label
        >
        <span class="muted"
          >按账号去重 · 少于 {{ heat?.threshold }} 人不显示数字，不能据此推算排队时间。</span
        >
      </template>
      <template v-else>
        <h2>
          {{
            page === '目录层级'
              ? site + '校区'
              : page === '用户权限'
                ? '账号与授权'
                : page === '评价审核'
                  ? '内容复核'
                  : '变更追踪'
          }}
        </h2>
        <em v-if="total != null">{{ total }}</em>
        <div class="spacer" />
        <form v-if="page === '用户权限' || page === '操作日志'" class="actions" @submit.prevent="load()">
          <label
            ><input :placeholder="page === '用户权限' ? '输入账号编号' : '输入完整追踪号'" v-model="term"
          /></label>
          <button class="btn">查询</button>
        </form>
        <button class="btn solid" v-if="tab === '校区目录'" @click="propose('create')">
          新增{{ label(level) }}
        </button>
      </template>
    </div>
    <div class="tabs" v-if="tabs.length">
      <button v-for="t in tabs" :key="t" :class="{ on: t === tab }" @click="choose(t)">{{ t }}</button>
    </div>
    <div class="actions trail" v-if="tab === '校区目录'">
      <button class="link" @click="visit(0)">{{ site }}</button>
      <button v-for="(v, i) in path" :key="v.id" class="link" @click="visit(i + 1)">/ {{ v.name }}</button>
    </div>
    <div class="notice" v-if="failure">
      {{ failure }} <button class="link" @click="load()">重新加载</button>
    </div>
    <p class="empty" v-else-if="loading">正在读取</p>
    <template v-else-if="page === '窗口热度' && heat">
      <div class="scroll">
        <table>
          <thead>
            <tr>
              <th>窗口</th>
              <th>近 24 小时浏览</th>
              <th>今日确认吃过</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="x in heat.items" :key="x.windowId">
              <td>{{ x.stall }}</td>
              <td>{{ x.views24h ?? '样本不足' }}</td>
              <td>{{ x.consentedToday ?? '样本不足' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="pager">更新于 {{ when(summary?.asOf) }} · 仅统计已授权记录</div>
    </template>
    <p class="empty" v-else-if="!rows.length">暂无符合条件的记录</p>
    <div class="scroll" v-else>
      <table v-if="page === '用户权限'">
        <thead>
          <tr>
            <th>账号编号</th>
            <th>角色</th>
            <th>授权校区</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in rows" :key="x.uid">
            <td>{{ x.uid }}</td>
            <td>{{ x.role === 'student' ? '学生' : '维护者' }}</td>
            <td>{{ x.scopes.join('、') || '—' }}</td>
            <td>{{ x.enabled ? '启用' : '已停用' }}</td>
            <td>
              <button v-if="actor?.uid !== x.uid" class="link" @click="inspect(x)">调整授权</button
              ><span v-else>本人</span>
            </td>
          </tr>
        </tbody>
      </table>
      <table v-else-if="tab === '校区目录'">
        <thead>
          <tr>
            <th>{{ label(level) }}</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in rows" :key="x.id">
            <td>
              <button class="link" v-if="level !== 'offer'" @click="visit(path.length, x)">
                {{ x.name }} ›</button
              ><span v-else>{{ x.name }}</span
              ><small> · {{ x.id.slice(0, 8) }}</small>
            </td>
            <td>{{ x.ambiguous ? '待核位置' : x.retired ? '已下架' : label(x.state) }}</td>
            <td>
              <div class="actions" v-if="!x.ambiguous && !x.retired">
                <template v-if="x.state === 'active'">
                  <button v-if="level !== 'offer'" class="link" @click="propose('rename', x)">更名</button>
                  <button v-if="level !== 'place'" class="link" @click="propose('move', x)">迁移</button>
                  <button class="link red-text" @click="propose('disable', x)">停用</button> </template
                ><button v-else-if="x.disabled" class="link" @click="propose('restore', x)">恢复</button
                ><span v-else>上级已停用</span>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
      <table v-else-if="tab === '变更申请'">
        <thead>
          <tr>
            <th>变更</th>
            <th>申请时间</th>
            <th>影响供给</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in rows" :key="x.id">
            <td>{{ label(x.action) }}{{ label(x.nodeType) }}</td>
            <td>{{ when(x.at) }}</td>
            <td>{{ x.affectedOffers }}</td>
            <td>{{ x.stale ? '目录已变化' : label(x.state) }}</td>
            <td><button class="link" @click="inspect(x)">查看申请</button></td>
          </tr>
        </tbody>
      </table>
      <table v-else-if="page === '操作日志'">
        <thead>
          <tr>
            <th>追踪号</th>
            <th>操作</th>
            <th>时间</th>
            <th>结果</th>
            <th>查看</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in rows" :key="x.id">
            <td>{{ x.traceId }}</td>
            <td>{{ x.resource === 'changes' ? x.operation : label(x.resource) }}</td>
            <td>{{ when(x.at) }}</td>
            <td>{{ x.result || '已记录' }}</td>
            <td><button class="link" @click="inspect(x)">追踪详情</button></td>
          </tr>
        </tbody>
      </table>
      <table v-else-if="page === '图片管理'">
        <thead>
          <tr>
            <th>菜品 / 规格</th>
            <th>地点</th>
            <th>类型</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in rows" :key="x.id">
            <td>{{ x.name }} · {{ x.spec }}</td>
            <td>{{ x.place }} · {{ x.stall }}</td>
            <td>{{ label(x.operation) }}</td>
            <td>{{ label(x.state) }}</td>
            <td><button class="link" @click="inspect(x)">授权详情</button></td>
          </tr>
        </tbody>
      </table>
      <table v-else-if="tab === '举报记录'">
        <thead>
          <tr>
            <th>对象</th>
            <th>举报分类</th>
            <th>次数</th>
            <th>举报处理</th>
            <th>评价状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in rows" :key="x.traceId + x.category">
            <td>{{ label(x.targetType) }} · {{ target(x) }}</td>
            <td>{{ x.category }}</td>
            <td>{{ x.count }}</td>
            <td>{{ label(x.status) }}</td>
            <td>{{ label(x.reviewState) }}</td>
          </tr>
        </tbody>
      </table>
      <table v-else>
        <thead>
          <tr>
            <th>对象</th>
            <th>原因</th>
            <th>状态</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in rows" :key="x.id">
            <td>{{ x.target.name }}</td>
            <td>{{ x.reason }}</td>
            <td>{{ label(x.status) }}</td>
            <td><button class="link" @click="inspect(x)">查看评价</button></td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="pager" v-if="!loading && !failure && page !== '窗口热度' && rows.length">
      第 {{ cursors.length }} 页 {{ total != null ? ' · 共 ' + total + ' 项' : '' }}
      <div class="actions">
        <button class="btn" :disabled="cursors.length === 1" @click="load(-1)">上一页</button
        ><button class="btn" :disabled="!next" @click="load(1)">下一页</button>
      </div>
    </div>
  </section>
  <ElDrawer
    :model-value="
      ['目录编辑', '授权范围', '目录预览', '目录申请', '评价处理', '图片处理', '操作详情'].includes(drawer)
    "
    :title="drawer"
    @close="close"
    size="min(520px,100%)"
    destroy-on-close
  >
    <template v-if="selected">
      <template v-if="drawer === '授权范围'">
        <p>账号编号 · {{ selected.uid }}</p>
        <label
          >角色<select v-model="selected.role">
            <option value="student">学生</option>
            <option value="maintainer">维护者</option>
          </select></label
        >
        <div v-if="selected.role === 'maintainer'">
          <h3>授权校区</h3>
          <label class="check" v-for="s in boot?.campuses" :key="s"
            ><input type="checkbox" v-model="selected.scopes" :value="s" />{{ s }}</label
          >
        </div>
        <label class="check"><input type="checkbox" v-model="selected.enabled" />启用账号</label>
      </template>
      <template v-if="drawer === '目录编辑' && proposal">
        <h2>
          {{ label(proposal.action) }}{{ label(level) }} · {{ selected.name || currentNode?.name || site }}
        </h2>
        <label v-if="proposal.action === 'move'"
          >目标{{ label(levels[path.length - 1])
          }}<select v-model="proposal.parentId">
            <option v-for="v in moveParents" :key="v.id" :value="v.id">
              {{ v.name }} · {{ v.id.slice(0, 8) }}
            </option>
          </select></label
        >
        <label v-if="level !== 'offer' && ['create', 'rename'].includes(proposal.action)"
          >名称<input v-model="proposal.name" maxlength="80"
        /></label>
        <button class="btn solid" @click="compare" :disabled="loading">预览变更</button>
      </template>
      <template v-if="(drawer === '目录预览' || drawer === '目录申请') && preview">
        <p class="notice">
          {{ label(preview.action) }}{{ label(preview.nodeType) }} · 涉及
          {{ preview.affectedWindows }} 个窗口与 {{ preview.affectedOffers }} 项供给。
        </p>
        <p class="warning" v-if="preview.requiresVerification">
          变更后需重新核实供应。{{ preview.withdrawMedia ? '同时解除关联图片。' : '' }}
        </p>
        <p v-for="w in preview.warnings" :key="w">{{ w }}</p>
        <p v-if="preview.reason">申请依据 · {{ preview.reason }}</p>
        <p v-if="preview.explanation">处理意见 · {{ preview.explanation }}</p>
        <ChangeDiff :diff="preview.diff" />
      </template>
      <template v-if="drawer === '操作详情'">
        <h2>{{ label(selected.resource) }} · {{ selected.result || '已记录' }}</h2>
        <p>{{ selected.traceId }}</p>
        <p>{{ when(selected.at) }}</p>
        <p>{{ selected.reason }}</p>
        <template v-if="change"
          ><h3>{{ change.item.name }}</h3>
          <p>
            原价 {{ price(change.old?.price) }} → 申请 {{ price(change.item.price) }} · 当前
            {{ price(change.current?.price) }}
          </p>
          <p>依据 · {{ change.proof }}</p>
          <p>处理意见 · {{ change.explanation || '待审核' }}</p>
        </template>
      </template>
      <template v-if="drawer === '图片处理'">
        <h2>{{ selected.name }} · {{ selected.spec }}</h2>
        <p>{{ selected.place }} · {{ selected.stall }}</p>
        <p>{{ label(selected.operation) }} · {{ label(selected.state) }} · {{ when(selected.at) }}</p>
        <p>{{ grant?.reason }}</p>
        <p v-if="grant?.photo">
          {{ grant.photo.author }} · {{ grant.photo.license }} · 至 {{ when(grant.photo.validUntil) }}
        </p>
        <p v-if="selected.actions.includes('approve') && !previews.length" class="warning">
          无法核对原图，暂不能通过。
        </p>
        <img
          v-for="(src, i) in previews"
          :src="src"
          :key="i"
          :alt="i ? '缩略图' : '待核图片'"
          class="picture"
        />
      </template>
      <template v-if="drawer === '评价处理'">
        <h2>{{ selected.target.name }} · {{ selected.stars }} 星</h2>
        <p>原因 · {{ selected.reason }}</p>
        <p class="evidence">{{ selected.comment || '无文字评价' }}</p>
        <p v-if="selected.appeal">申诉内容 · {{ selected.appeal }}</p>
      </template>
      <label v-if="buttons.length">处理理由<input v-model="reason" maxlength="160" /></label>
      <p v-if="modalError" class="warning">{{ modalError }}</p>
    </template>
    <template #footer
      ><div class="actions">
        <button class="btn" :disabled="busy" @click="close">关闭</button>
        <button
          v-for="k in buttons"
          :key="k"
          class="btn"
          :class="{ solid: !['reject', '驳回', 'hide', 'revoke'].includes(k) }"
          @click="perform(k)"
          :disabled="
            busy ||
            (drawer === '图片处理' && k === 'approve' && !previews.length) ||
            (drawer === '授权范围' && selected?.role === 'maintainer' && !selected.scopes.length)
          "
        >
          {{ label(k) }}
        </button>
      </div></template
    >
  </ElDrawer>
</template>
<style scoped>
.trail {
  padding: 16px 24px;
}
.picture {
  max-width: 100%;
  max-height: 420px;
  display: block;
  margin: 10px auto;
}
.operations .card-title label {
  display: flex;
  align-items: center;
  gap: 12px;
  white-space: nowrap;
}
</style>
