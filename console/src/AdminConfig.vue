<script setup lang="ts">
import { ref, computed } from 'vue'
import { ElDrawer } from 'element-plus'
import { site, boot, filter, drawer, busy, modalError, service, managesUsers } from './store'
import { type Settings, clone } from './domain'
import { usePanel, label, when, type Diff } from './operations'
import ChangeDiff from './ChangeDiff.vue'
type Values = Settings & {
  recentDays: number
  feedbackThreshold: number
  ttlSeconds: number
  reviewWeightPercent: number
  reviewTrendDays: number
}
interface Config {
  assistantUsage?: {
    enabled: boolean
    attempts: number
    limit: number
    remaining: number
    active: number
    successes: number
    reportedTokens: number
    cooldown: number
  }
  config_version: number
  server_time: number
  editable: string[]
  values: Values
}
interface Draft {
  id: string
  state: string
  revision: number
  base: number
  config_version: number
  author: string
  createdAt?: number
  starts?: number
  ends?: number
  canRestore: boolean
  canReview: boolean
  canWithdraw: boolean
  stale: boolean
  diff?: Diff[]
  reason: string
  explanation: string
  warnings?: string[]
  patch?: unknown
}
const { rows, total, cursors, next, loading, failure, reason, start, run, list, submit, close } =
  usePanel<Draft>()
const tab = ref(['变更申请', '发布历史'].includes(filter.value) ? filter.value : '当前配置'),
  editing = ref(false),
  current = ref<Config>(),
  draft = ref<Values>(),
  selected = ref<Draft>()
const begins = ref(''),
  ends = ref('')
let body: Record<string, unknown>
const fields = [
  { k: 'topN', min: 1, max: 3, title: '推荐数量' },
  { k: 'recentDays', min: 1, max: 90, title: '回顾天数' },
  { k: 'feedbackThreshold', min: 2, max: 20, title: '反馈门槛' },
  { k: 'ttlSeconds', min: 1, max: 86400, title: '核实有效期（秒）' },
  { k: 'reviewTrendDays', min: 1, max: 3650, title: '评价趋势天数' },
  { k: 'reviewWeightPercent', min: 0, max: 100, title: '评价权重（%）' },
] as const
const production = __LIVE__
const live = computed(() => tab.value === '当前配置')
// The gateway also checks the role. Never render an unexpected field, even on a stale response.
const usage = computed(() => {
  const u = current.value?.assistantUsage
  if (!managesUsers.value || u === undefined) return
  if (!u || typeof u.enabled !== 'boolean') return null
  const counters = [u.attempts, u.remaining, u.limit, u.active, u.successes, u.reportedTokens, u.cooldown]
  if (counters.some(n => !Number.isSafeInteger(n) || n < 0) ||
      u.limit !== u.remaining + u.attempts || u.successes + u.active > u.attempts) return null
  return u
})
const history = computed(() => tab.value === '发布历史')
const toStamp = (raw: string) => (raw ? Date.parse(raw + ':00+08:00') / 1000 : undefined)
function load(name: string, direction = 0) {
  tab.value = name
  filter.value = name
  editing.value = false
  begins.value = ''
  ends.value = ''
  close()
  current.value = undefined
  draft.value = undefined
  if (live.value)
    return run(
      () => service().admin<Config>('config', { campus: site.value }),
      (c) => {
        current.value = c
        draft.value = clone(c.values)
      },
    )
  return list(history.value ? 'config/history' : 'config/drafts', { campus: site.value }, direction)
}
load(tab.value)
function preview(version?: number) {
  const update: Record<string, unknown> = {}
  if (version === undefined) {
    if (!draft.value || !current.value) return
    for (const [k, v] of Object.entries(draft.value))
      if (
        current.value.editable.includes(k) &&
        JSON.stringify(current.value.values[k as keyof Values]) !== JSON.stringify(v)
      )
        update[k] = v
    if (!Object.keys(update).length) {
      failure.value = '请先修改配置'
      return
    }
  }
  body = {
    campus: site.value,
    base: boot.value!.config_version,
    ...(version
      ? { restoreVersion: version }
      : { patch: update, starts: toStamp(begins.value), ends: toStamp(ends.value) }),
  }
  run(
    () => service().admin<Draft>('config/preview', {}, body),
    (result) => {
      selected.value = result
      start('配置预览')
    },
  )
}
function inspect(d: Draft) {
  if (history.value) {
    selected.value = d
    start('配置历史')
    return
  }
  run(
    () => service().admin<Draft>('config/drafts/' + d.id),
    (r) => {
      selected.value = r
      start('配置申请')
    },
  )
}
function action(k: 'withdraw' | 'approve' | 'reject' | 'submit') {
  const d = selected.value!
  if (k === 'submit')
    return submit('确认提交草稿？', '另一位校区维护者确认后生效。', 'config/drafts', body, '草稿已提交')
  const withdrawing = k === 'withdraw'
  const title = withdrawing ? '撤回草稿' : k === 'approve' ? '同意发布' : '驳回申请'
  return submit(
    '确认' + title + '？',
    site.value + '校区 · 基准 v' + d.base,
    'config/drafts/' + d.id + (withdrawing ? '/withdraw' : '/review'),
    { base: d.revision, ...(withdrawing ? {} : { ok: k === 'approve' }) },
    title + '成功',
  )
}
</script>
<template>
  <section class="card management">
    <div class="card-title">
      <h2>{{ site }}校区策略</h2>
      <em>v{{ boot?.config_version }}</em>
      <div class="spacer" />
      <button v-if="live && !editing && current" class="btn solid" @click="editing = true">修改配置</button>
    </div>
    <div class="tabs">
      <button
        v-for="t in ['当前配置', '变更申请', '发布历史']"
        :key="t"
        :class="{ on: t === tab }"
        @click="load(t)"
      >
        {{ t }}
      </button>
    </div>
    <p v-if="loading" class="empty">正在读取配置</p>
    <div v-if="failure" class="notice">
      {{ failure }} <button class="link" @click="load(tab)">重新读取</button>
    </div>
    <section v-if="usage !== undefined && live && current && !loading && !failure && !editing"
      class="ai-usage" aria-label="选餐助手用量" aria-live="polite">
      <strong>DeepSeek · 选餐助手</strong>
      <span v-if="!usage">用量数据异常，请重新读取</span>
      <span v-else-if="!usage.enabled">已关闭</span>
      <template v-else>
        <span>{{ !usage.remaining ? '额度已用完' : usage.cooldown ? '冷却中 · 读取时剩余 ' + usage.cooldown + ' 秒' : '已启用' }}</span>
        <span>已请求 {{ usage.attempts }} / {{ usage.limit }} 次 · 剩余 {{ usage.remaining }} 次</span>
        <span>处理中 {{ usage.active }} · 成功 {{ usage.successes }} · 已报告 {{ usage.reportedTokens }} tokens</span>
      </template>
      <button class="link" type="button" @click="load(tab)">刷新用量</button>
      <small v-if="production">与 Android 共用的正式服务进程 · {{ when(current.server_time) }} 读取 · 重启后重新计数。</small>
      <small v-else>本控制台服务进程 · {{ when(current.server_time) }} 读取 · 重启后重新计数，不含独立 Android 服务。</small>
      <small v-if="usage?.enabled">全校区合计，超时也占次数。费用以服务商账单为准。</small>
    </section>
    <form v-if="!loading && live && draft && current" class="config" @submit.prevent="preview()">
      <fieldset :disabled="!editing">
        <div class="form-grid">
          <label
            >默认预算（元）<select v-model="draft.defaultBudget">
              <option v-for="v in current.values.budgets" :key="v" :value="v">{{ v }}</option>
            </select></label
          >
          <label v-for="f in fields" :key="f.k"
            >{{ f.title }}<input v-model.number="draft[f.k]" required type="number" :min="f.min" :max="f.max"
          /></label>
          <label
            >收藏权重<input type="number" step="any" v-model.number="draft.weights.favorite" required
          /></label>
        </div>
        <label>校区公告<textarea maxlength="300" v-model="draft.announcement" rows="2" /></label>
        <details v-if="editing">
          <summary>定时生效和恢复（北京时间）</summary>
          <p>服务时间 {{ when(current.server_time) }}，留空由复核人立即发布。</p>
          <label>生效时间<input type="datetime-local" v-model="begins" /></label>
          <label>恢复原值时间<input type="datetime-local" v-model="ends" /></label>
        </details>
      </fieldset>
      <div v-if="editing" class="actions">
        <button class="btn solid" type="submit">预览变更</button
        ><button type="button" class="btn" @click="load(tab)">取消</button>
      </div>
    </form>
    <template v-else-if="!live && !loading && !failure">
      <p class="empty" v-if="!rows.length">暂无记录</p>
      <div class="scroll" v-else>
        <table>
          <thead>
            <tr>
              <th>版本</th>
              <th>状态</th>
              <th>生效时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="d in rows" :key="d.id || d.config_version">
              <td>v{{ history ? d.config_version : d.base }} {{ d.author }}</td>
              <td>{{ d.stale ? '版本已变化' : d.state === 'active' ? '当前生效' : label(d.state) }}</td>
              <td>{{ d.starts ? when(d.starts) : '通过后生效' }}</td>
              <td>
                <button class="link" @click="inspect(d)">{{ history ? '查看版本' : '查看申请' }}</button
                ><button v-if="d.canRestore" class="link" @click="preview(d.config_version)">恢复此版</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="pager">
        共 {{ total }} 项
        <button class="btn" :disabled="cursors.length === 1" @click="load(tab, -1)">上一页</button
        ><button class="btn" :disabled="!next" @click="load(tab, 1)">下一页</button>
      </div>
    </template>
  </section>
  <ElDrawer
    :model-value="['配置预览', '配置申请', '配置历史'].includes(drawer)"
    size="min(500px,100%)"
    :title="drawer"
    @close="close"
    destroy-on-close
  >
    <template v-if="selected">
      <p class="notice">
        {{ site }}校区 · {{ selected.starts ? when(selected.starts) : '通过后生效' }}
        {{ selected.ends ? '至 ' + when(selected.ends) : '' }}
      </p>
      <p v-for="w in selected.warnings" :key="w">{{ w }}</p>
      <p v-if="selected.reason">申请理由 · {{ selected.reason }}</p>
      <p v-if="selected.explanation">复核依据 · {{ selected.explanation }}</p>
      <ChangeDiff :diff="selected.diff" />
      <label v-if="drawer === '配置预览' || selected.canReview || selected.canWithdraw"
        >处理理由<input v-model="reason" maxlength="160"
      /></label>
      <p v-if="modalError" class="warning">{{ modalError }}</p>
    </template>
    <template #footer
      ><div class="actions" v-if="selected">
        <button class="btn" @click="close" :disabled="busy">关闭</button>
        <button v-if="drawer === '配置预览'" class="btn solid" @click="action('submit')" :disabled="busy">
          提交草稿
        </button>
        <button v-if="selected.canWithdraw" class="btn" @click="action('withdraw')" :disabled="busy">
          撤回草稿
        </button>
        <template v-if="selected.canReview"
          ><button class="btn" @click="action('reject')" :disabled="busy">驳回</button
          ><button class="btn solid" @click="action('approve')" :disabled="busy">同意发布</button></template
        >
      </div></template
    >
  </ElDrawer>
</template>

<style scoped>
.ai-usage {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 18px;
  padding: 14px 16px;
  margin: 14px 0;
  border-radius: 10px;
  background: #f1f8f5;
  font-size: 14px;
}
.ai-usage small {
  width: 100%;
  color: #596575;
}
</style>
