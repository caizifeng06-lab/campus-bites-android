<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElDrawer } from 'element-plus'
import { ArrowRight, RefreshCw, Check, RotateCcw } from 'lucide-vue-next'
import {
  configDrafts,
  go,
  actor,
  boot,
  busy,
  confirmAction,
  drawer,
  entries,
  photos,
  meal,
  modalError,
  offers,
  phone,
  record,
  report,
  requestChange,
  review,
  scene,
  show,
  site,
} from './store'
import {
  amount,
  clone,
  describe,
  photoOp,
  price,
  reviewable,
  safeLink,
  time,
  type Offer,
  type Change,
  type Media,
} from './domain'
import type { Entry } from './demo'
import { when } from './operations'
import Photo from './Photo.vue'
const usesService = __SERVICE__ === true
const x = ref<Change>(),
  o = ref<Offer>(),
  log = ref<Entry>()
const why = ref(''),
  val = ref(''),
  op = ref(''),
  mode = ref(false),
  choice = ref(''),
  venue = ref(0),
  photoIndex = ref(0),
  taken = ref(''),
  evidence = ref('')
const staple = ref('')
const ingredients = ref<'verify' | 'clear' | 'omit'>('omit')
const checkedTags = ref<string[]>([]),
  checkedFree = ref<string[]>([]),
  source = ref('')
const names = [
  '申请详情',
  ...(usesService ? [] : ['手机端模拟']),
  '变更记录',
  '新增菜品',
  '调整供应',
  '提交变更',
  '菜品详情',
  ...(usesService ? [] : ['图片投稿']),
]
const submissionDrawers = ['提交变更', '新增菜品', '调整供应', ...(usesService ? [] : ['手机端模拟'])]
const last = ref('')
const mobileItem = computed(() => offers.value.find((t) => t.id === choice.value))
const snap = computed(() => (mobileItem.value ? phone(mobileItem.value) : undefined))
function pick() {
  if (mobileItem.value) {
    phone(mobileItem.value)
    val.value = ''
    why.value = ''
    modalError.value = ''
  }
}
function mobile() {
  if (usesService) return
  choice.value = offers.value.find((t) => t.id === last.value)?.id || offers.value[0]?.id || ''
  pick()
  show('手机端模拟')
}
function inspect(item: Change) {
  x.value = item
  why.value = ''
  show('申请详情')
}
function history(item: Entry) {
  log.value = clone(item)
  show('变更记录')
}
function detail(item: Offer) {
  o.value = clone(item)
  show('菜品详情')
}
const venues = computed(() => {
  if (!usesService) return scene.value.windows
  return Array.from(new Map(offers.value.filter((r) => r.windowId).map((r) => [r.windowId, r])).values())
})
function edit(item?: Offer, supply = false) {
  if (item) o.value = clone(item)
  else
    o.value = {
      id: crypto.randomUUID(),
      revision: 0,
      campus: site.value,
      place: '',
      floor: '',
      stall: '',
      name: '',
      spec: '标准份',
      period: meal.value,
      price: null,
      status: '供应',
    }
  ingredients.value = 'omit'
  staple.value = ''
  checkedTags.value = []
  checkedFree.value = []
  source.value = ''
  mode.value = supply
  venue.value = 0
  op.value = item ? (supply ? (item.status === '供应' ? '暂停供应' : '重新供应') : '价格变更') : '新增'
  if (usesService && item?.kind === '周边') op.value = '周边纠错'
  why.value = ''
  val.value = String(item?.price ?? '')
  show(!item ? '新增菜品' : supply ? '调整供应' : '提交变更')
}
function image(item: Offer) {
  o.value = clone(item)
  why.value = ''
  evidence.value = ''
  taken.value = ''
  photoIndex.value = photos.findIndex((p) => p.name === item.name)
  show('图片投稿')
}
function invalid(s: string) {
  modalError.value = s
}
function judge(ok: boolean) {
  if (!x.value || !why.value.trim()) return invalid('请填写审核依据或驳回理由')
  const target = x.value,
    reason = why.value.trim()
  confirmAction(
    ok ? '确认通过审核？' : '确认驳回申请？',
    target.item.name +
      ' · ' +
      describe(target) +
      (ok ? '。采纳后请刷新目录核对发布结果。' : '。驳回后目录保持不变。'),
    () => review(target, ok, reason),
  )
}
function send() {
  const student = !usesService && drawer.value === '手机端模拟'
  const target = student ? mobileItem.value : o.value
  if (!target) return
  if (target.status.startsWith('窗口')) return invalid('窗口未营业，请先提交窗口复业申请')
  const row = clone(target),
    operation = student ? '价格变更' : op.value
  if (student && snap.value?.version !== row.revision) return invalid('目录已变化，请先刷新手机端')
  if (operation === '新增') {
    const w = venues.value[venue.value]
    if (!w || !row.name.trim() || !row.spec.trim()) return invalid('请填写窗口、菜名和规格')
    Object.assign(row, {
      place: w.place,
      stall: w.stall,
      floor: w.floor,
      windowId: w.windowId,
      name: row.name.trim(),
      spec: row.spec.trim(),
    })
    if (offers.value.some((t) => t.windowId === row.windowId && t.spec === row.spec && t.name === row.name))
      return invalid('同窗口已有该菜品规格')
  }
  if (['新增', '价格变更', '核实供应', '重新供应', '周边纠错'].includes(operation)) {
    const n = amount(val.value)
    if (n == null) return invalid('价格须在 0 至 999.99 元之间，最多两位小数')
    if (['价格变更', '周边纠错'].includes(operation) && n === row.price)
      return invalid('申请价格应与当前价格不同')
    if (usesService && !student && operation !== '周边纠错') {
      row.ingredientMode = ingredients.value
      if (ingredients.value === 'verify') {
        if (!source.value.trim() || !(checkedTags.value.length || checkedFree.value.length || staple.value))
          return invalid('请选择核实项并填写独立配料依据')
        row.stapleDeclaration = staple.value || undefined
        row.ingredientProof = source.value.trim()
        row.tags = [...checkedTags.value]
        row.knownFree = [...checkedFree.value]
      }
    }
    row.price = n
    row.status = '供应'
  } else row.status = operation
  if (!why.value.trim()) return invalid('请填写可核对的依据')
  if (usesService && /[\r\n\t]/.test(why.value)) return invalid('请使用单行文字')
  const reason = why.value.trim()
  confirmAction('确认提交申请？', row.name + ' · ' + operation + '。提交后需由其他维护者审核。', async () => {
    if (student) last.value = row.id
    await requestChange(operation, row, reason, student)
    if (student) go('工作台')
  })
}
function submitPhoto() {
  const p = photos[photoIndex.value]
  if (!o.value || !p || !evidence.value.trim() || !taken.value || taken.value > boot.value!.day)
    return invalid('请使用同款样本，并填写授权核对说明与拍摄日期')
  if (o.value.name !== p.name) return invalid('样本与菜品不匹配，不能跨菜品绑定')
  const row = clone(o.value)
  row.media = { ...p, taken: taken.value }
  confirmAction('提交图片审核？', '审核通过前保留当前展示。', () =>
    requestChange(photoOp, row, evidence.value.trim()),
  )
}
function refreshMobile() {
  if (snap.value && mobileItem.value) {
    snap.value.shown = mobileItem.value.price
    snap.value.version = mobileItem.value.revision
    modalError.value = ''
    report('已重读最新价格')
  }
}
function rollback() {
  const e = log.value
  if (!e || !boot.value || !why.value.trim()) return invalid('请填写回退原因')
  if (e.previous) {
    const current = offers.value.find((t) => t.id === e.previous?.id)
    if (!current) return invalid('请切换至原申请的餐次后再发起回退')
    if (current.revision !== e.version) return invalid('该菜品已有新修订，请先刷新')
    const row = { ...current, price: e.previous.price }
    confirmAction('提交价格回退申请？', '将按当前修订发起反向改价，仍需他人复核。', () =>
      requestChange('价格变更', row, why.value.trim()),
    )
  }
  if (e.priorConfig) {
    if (e.version !== boot.value.config_version) return invalid('配置已有新版本，请先刷新')
    const prior = clone(e.priorConfig)
    if (configDrafts[site.value]) return invalid('请先处理该校区已有的草稿')
    confirmAction('申请回退配置？', '旧值会作为草稿，另一人复核后发布新版本。', () => {
      const b = scene.value.boot
      configDrafts[site.value] = {
        by: actor.value!.user,
        base: b.config_version,
        settings: prior,
        reason: why.value.trim(),
      }
      record('申请回退配置', site.value, 'v' + b.config_version, '恢复 v' + prior.config_version, why.value, {
        version: b.config_version,
      })
      show('')
      report('请由其他维护者在运营配置复核回退草稿')
    })
  }
}
function conflict() {
  if (!x.value || usesService) return
  const row = offers.value.find((t) => t.id === x.value?.item.id)
  if (!row) return
  const prev = clone(row)
  row.revision = ++scene.value.boot.catalog_version
  row.price = (row.price || 0) + 1
  record('模拟并发改价', row.name, price(prev.price), price(row.price), '另一位维护者先行更新', {
    actor: '并发会话',
    trace: x.value.id,
  })
  report('已产生另一项修订，尝试通过可验证冲突')
}
const actions = computed(() =>
  usesService && o.value?.kind === '周边'
    ? ['周边纠错']
    : mode.value
      ? ['核实供应', '暂停供应', '重新供应', '售罄']
      : ['价格变更', '核实供应', '暂停供应'],
)
const allowedReview = computed(() => x.value && actor.value && reviewable(actor.value, x.value))
const photo = computed<Media | null | undefined>(() =>
  drawer.value === '申请详情'
    ? x.value?.item.media || x.value?.old?.media
    : drawer.value === '图片投稿'
      ? photos[photoIndex.value]
      : o.value?.media,
)
const historyList = computed(() => entries.value.filter((y) => y.trace === log.value?.trace).reverse())
watch(drawer, () => {
  if (drawer.value === '变更记录') why.value = ''
})
defineExpose({ mobile, inspect, edit, detail, image, history })
</script>
<template>
  <ElDrawer
    :model-value="names.includes(drawer)"
    :title="drawer"
    :show-close="!busy"
    :close-on-click-modal="!busy"
    :close-on-press-escape="!busy"
    :size="'min(510px, 100%)'"
    @close="show('')"
    destroy-on-close
  >
    <div class="context">
      {{ usesService ? '校区管理' : '模拟数据' }} · {{ site }}校区 · {{ meal }} · {{ boot?.day }}
    </div>
    <template v-if="drawer === '申请详情' && x">
      <div class="feature">
        <Photo :media="x.item.media || x.old?.media" />
        <div>
          <h2>{{ x.item.name }} · {{ x.item.spec }}</h2>
          <small
            >{{ x.item.place }} {{ x.item.floor }} · {{ x.item.stall }}
            {{ x.item.media?.kind || x.old?.media?.kind }}</small
          >
        </div>
      </div>
      <dl>
        <dt>申请编号</dt>
        <dd>{{ x.id }}</dd>
        <dt>提交身份</dt>
        <dd>{{ x.author }} · {{ time(x.at) }}</dd>
        <dt>类型与状态</dt>
        <dd>{{ x.operation }} · {{ x.result }}</dd>
      </dl>
      <div class="compare">
        <div>
          原数据 · v{{ x.old?.revision ?? 0
          }}<strong>{{
            x.operation === photoOp ? x.old?.media?.kind || '暂无图片' : price(x.old?.price)
          }}</strong
          >{{ x.old?.status || '未收录' }}
        </div>
        <ArrowRight />
        <div>
          申请内容<strong>{{
            x.operation === photoOp ? x.item.media?.kind || '举报下架' : price(x.item.price)
          }}</strong
          >{{ x.item.status }}
        </div>
      </div>
      <p v-if="usesService && x.current">
        当前 · {{ price(x.current.price) }} · {{ x.current.status }} · 修订 {{ x.current.revision }}
      </p>
      <p class="notice" v-if="usesService && x.item.tags">
        主食 · {{ x.ingredients?.stapleDeclaration || '未核实' }}<br />申请口味标签 ·
        {{ x.item.tags.join('、') || '未核实' }}<br />已确认不含 ·
        {{ x.item.knownFree?.join('、') || '未核实' }}。{{
          x.ingredients?.mode === 'verify'
            ? '配料依据 · ' + x.ingredients.proof
            : x.ingredients?.mode === 'clear'
              ? '将清空原声明'
              : x.operation === '价格变更'
                ? '价格变更不延长原配料有效期'
                : '无新配料核实'
        }}
      </p>
      <h3>提交依据</h3>
      <p class="evidence">{{ x.proof }}</p>
      <p v-if="x.result !== '待审核'">{{ x.reviewer }} · {{ time(x.reviewed) }} · {{ x.explanation }}</p>
      <p v-else-if="!allowedReview" class="warning">
        {{ x.mine ? '不能审核本人申请，请切换另一名同校区维护者。' : '当前身份不能审核此申请。' }}
      </p>
      <p v-else-if="x.operation === '价格变更'" class="notice">
        请核对当餐价牌和配料信息。新价格仅更新目录，已记餐的价格快照保持不变。
      </p>
    </template>
    <template v-if="!usesService && drawer === '手机端模拟' && mobileItem && snap">
      <p class="notice">合成学生视角 · 此处演示提交和主动刷新。没有连接真实手机或个人账本。</p>
      <label
        >选择菜品<select v-model="choice" @change="pick">
          <option v-for="row in offers" :value="row.id" :key="row.id">
            {{ row.name }} · {{ row.place }} {{ row.stall }} · {{ row.spec }}
          </option>
        </select></label
      >
      <div class="feature">
        <Photo :media="mobileItem.media" />
        <div>
          <h2>手机端报价 {{ price(snap.shown) }}</h2>
          <small>修订 v{{ snap.version }}</small>
        </div>
        <button class="btn" @click="refreshMobile"><RefreshCw />刷新手机端</button>
      </div>
      <div class="notice">
        历史消费快照（模拟） <b>{{ price(snap.history) }}</b> · 不随改价更新
      </div>
      <label>申请价格（元）<input v-model="val" inputmode="decimal" placeholder="请输入新价格" /></label>
    </template>
    <template v-if="['新增菜品', '提交变更', '调整供应', '菜品详情', '图片投稿'].includes(drawer) && o">
      <template v-if="drawer === '新增菜品'">
        <label
          >食堂与窗口<select v-model="venue">
            <option v-for="(v, i) in venues" :key="i" :value="i">
              {{ v.place }} {{ v.floor }} {{ v.stall }}
            </option>
          </select></label
        >
        <label>菜品名称<input maxlength="80" v-model="o.name" /></label
        ><label>规格<input v-model="o.spec" maxlength="100" /></label>
      </template>
      <div v-else class="feature">
        <Photo :media="o.media" />
        <div>
          <h2>{{ o.name }} · {{ price(o.price) }}</h2>
          <small>{{ o.place }} {{ o.floor }} · {{ o.stall }} · {{ o.spec }}</small>
        </div>
      </div>
      <template v-if="drawer === '菜品详情'">
        <dl>
          <dt>供给编号</dt>
          <dd>{{ o.id }}</dd>
          <dt>当前状态</dt>
          <dd>{{ o.status }}</dd>
          <dt>修订版本</dt>
          <dd>v{{ o.revision }}</dd>
          <template v-if="usesService">
            <dt>历史参考价</dt>
            <dd>{{ o.referencePriceCents != null ? price(o.referencePriceCents / 100) : '无' }}</dd>
            <dt>菜品评分</dt>
            <dd>{{ o.ratingSummary?.average ?? o.ratingSummary?.sample }}</dd>
            <dt>店铺评分</dt>
            <dd>{{ o.placeRatingSummary?.average ?? o.placeRatingSummary?.sample }}</dd>
            <dt>主食</dt>
            <dd>{{ o.hasStaple === false ? '无主食' : o.stapleKind || '未核实' }}</dd>
            <dt>口味</dt>
            <dd>{{ o.tags?.join('、') || '未核实' }}</dd>
            <dt>核实不含</dt>
            <dd>{{ o.knownFree?.join('、') || '未核实' }}</dd>
            <dt>核实时间</dt>
            <dd>{{ when(o.verifiedAt) }}</dd>
            <dt>有效至</dt>
            <dd>{{ when(o.expiresAt) }}</dd>
          </template>
        </dl>
      </template>
      <template v-if="!usesService && drawer === '图片投稿'">
        <p class="notice">仅使用本地授权样本模拟，拍摄日期为演练字段。请确认菜品和规格一致。</p>
        <label
          >选择同款参考<select v-model="photoIndex">
            <option :value="-1">请选择匹配素材</option>
            <option v-for="(p, i) in photos" :value="i" :key="i">{{ p.name }}</option>
          </select></label
        >
        <label>模拟拍摄日期<input type="date" v-model="taken" :max="boot?.day" /></label>
        <label>授权核对说明<input v-model="evidence" maxlength="160" /></label>
      </template>
      <label v-if="['提交变更', '调整供应'].includes(drawer)"
        >变更类型<select v-model="op">
          <option v-for="s in actions" :key="s">{{ s }}</option>
        </select></label
      >
      <label
        v-if="['新增菜品', '提交变更', '调整供应'].includes(drawer) && !['暂停供应', '售罄'].includes(op)"
        >报价（元）<input inputmode="decimal" v-model="val"
      /></label>
      <template
        v-if="
          usesService &&
          op !== '周边纠错' &&
          ['新增菜品', '提交变更', '调整供应'].includes(drawer) &&
          !['暂停供应', '售罄'].includes(op)
        "
      >
        <label
          >配料核实<select v-model="ingredients">
            <option value="omit">
              {{ op === '价格变更' ? '只改价格，不延长配料有效期' : '本次未核实配料' }}
            </option>
            <option value="verify">按窗口证据核实</option>
            <option value="clear">清空原有声明</option>
          </select></label
        >
        <template v-if="ingredients === 'verify'">
          <label
            >主食核实<select v-model="staple">
              <option value="">未知</option>
              <option v-for="k in ['饭类', '面食', '粥', '无主食']" :key="k">{{ k }}</option>
            </select></label
          >
          <h3>口味</h3>
          <label class="check" v-for="t in boot?.tags" :key="t"
            ><input type="checkbox" v-model="checkedTags" :value="t" />{{ t }}</label
          >
          <h3>经核实不含</h3>
          <label class="check" v-for="t in boot?.allergens" :key="t"
            ><input type="checkbox" v-model="checkedFree" :value="t" />{{ t }}</label
          >
          <label>配料核实依据<input maxlength="160" v-model="source" /></label>
        </template>
      </template>
    </template>
    <template v-if="drawer === '变更记录' && log">
      <h2>{{ log.target }}</h2>
      <p>追踪编号 {{ log.trace }}</p>
      <div class="trace" v-for="(e, i) in historyList" :key="i">
        <b>{{ e.label }}</b><small
          >{{ e.actor }} · {{ new Date(e.at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' }) }} · v{{
            e.version
          }}</small
        >
        <p>{{ e.before }} → {{ e.after }}</p>
        <p>{{ e.reason }}</p>
      </div>
      <label v-if="log.previous || log.priorConfig">回退原因<input maxlength="160" v-model="why" /></label>
    </template>
    <template
      v-if="
        photo &&
        (drawer === '菜品详情' ||
          drawer === '图片投稿' ||
          (drawer === '申请详情' && x?.operation === photoOp))
      "
    >
      <Photo class="large" :media="photo" />
      <dl>
        <dt>类型与作者</dt>
        <dd>{{ photo.kind }} · {{ photo.author }}</dd>
        <dt>授权依据</dt>
        <dd>
          <a :href="safeLink(photo.terms)" target="_blank" rel="noopener">{{ photo.license }}</a> ·
          <a :href="safeLink(photo.source)" target="_blank" rel="noopener">原始来源</a>
        </dd>
        <dt>拍摄日期</dt>
        <dd>{{ photo.taken || '未提供' }}</dd>
      </dl>
    </template>
    <label v-if="(drawer === '申请详情' && allowedReview) || submissionDrawers.includes(drawer)">
      {{ drawer === '申请详情' ? '审核依据 / 驳回理由' : '提交依据'
      }}<textarea
        rows="3"
        v-model="why"
        maxlength="160"
        placeholder="填写可核对的事实，不含个人信息"
      ></textarea>
    </label>
    <p v-if="modalError" role="alert" class="warning">{{ modalError }}</p>
    <template #footer>
      <div class="actions" v-if="drawer === '申请详情' && allowedReview">
        <button v-if="!usesService && x?.operation === '价格变更'" class="link" @click="conflict">
          模拟并发
        </button>
        <div class="spacer" />
        <button class="btn danger" :disabled="busy" @click="judge(false)">驳回</button
        ><button class="btn solid" :disabled="busy" @click="judge(true)"><Check />审核通过</button>
      </div>
      <button class="btn solid" v-else-if="!usesService && drawer === '图片投稿'" @click="submitPhoto">
        提交图片审核
      </button>
      <button class="btn solid" v-else-if="submissionDrawers.includes(drawer)" :disabled="busy" @click="send">
        {{ !usesService && drawer === '手机端模拟' ? '提交价格纠错' : '提交申请' }}
      </button>
      <button
        class="btn solid"
        v-else-if="drawer === '变更记录' && (log?.previous || log?.priorConfig)"
        @click="rollback"
      >
        <RotateCcw />{{ log?.previous ? '申请回退' : '回退配置' }}
      </button>
      <button class="btn" v-else @click="show('')">关闭</button>
    </template>
  </ElDrawer>
</template>
