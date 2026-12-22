<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElDrawer, ElPagination } from 'element-plus'
import { Search, Plus, ChevronRight } from 'lucide-vue-next'
import {
  actor,
  boot,
  canEdit,
  configDrafts,
  confirmAction,
  drawer,
  entries,
  filter,
  index,
  limit,
  meal,
  modalError,
  offers,
  page,
  photosWaiting,
  query,
  record,
  report,
  requestChange,
  scene,
  show,
  site,
  users,
} from './store'
import { clone, photoOp, time, type Account, type Boot, type Offer, type Change } from './domain'
import type { Entry, Place } from './demo'
import MediaSubmission from './MediaSubmission.vue'
import AdminQueue from './AdminQueue.vue'
import Photo from './Photo.vue'
const usesService = __SERVICE__ === true
const submission = ref<InstanceType<typeof MediaSubmission>>()
const showingQueue = computed(
  () => usesService && page.value === '图片管理' && ['待审核', '申请记录'].includes(filter.value),
)
const emit = defineEmits<{ inspect: [Change]; history: [Entry]; detail: [Offer]; editImage: [Offer] }>()
const search = (...s: string[]) => s.join(' ').toLowerCase().includes(query.value.trim().toLowerCase())
const subset = <T,>(arr: T[]) => arr.slice((index.value - 1) * limit, index.value * limit)
const media = computed(() =>
  offers.value.filter(
    (o) =>
      search(o.name, o.place, o.stall, o.spec) &&
      (filter.value === '全部' || (filter.value === '缺图' ? !o.media : !!o.media)),
  ),
)
const images = computed(() =>
  photosWaiting.value.filter((x) => search(x.item.name, x.item.place, x.item.stall, x.item.spec)),
)
const people = computed(() =>
  users.value.filter(
    (u) =>
      search(u.user, u.scopes.join(''), role(u)) && (filter.value === '全部' || filter.value === role(u)),
  ),
)
const logs = computed(() => entries.value.filter((e) => search(e.target, e.trace, e.actor, e.label)))
const sites = computed(() =>
  usesService
    ? Array.from(new Map(offers.value.map((x) => [x.windowId || x.place + x.stall, x])).values()).map(
        (o) => ({ ...o, windowId: o.windowId || '' }),
      )
    : scene.value.windows,
)
const venues = computed(() => sites.value.filter((w) => search(w.place, w.floor, w.stall)))
const total = computed(() =>
  page.value === '用户权限'
    ? people.value.length
    : page.value === '食堂与窗口'
      ? venues.value.length
      : page.value === '操作日志'
        ? logs.value.length
        : filter.value === '待审核'
          ? images.value.length
          : media.value.length,
)
const titles: Record<string, string> = {
  食堂与窗口: '校区目录',
  用户权限: '账号与权限',
  操作日志: usesService ? '可见申请记录' : '变更历史',
  图片管理: '图片与绑定',
}
const role = (u: Account) => ({ maintainer: '目录维护者', admin: '账号管理员', student: '学生' })[u.role]
const who = ref<Account>(),
  venue = ref<Place>(),
  reason = ref(''),
  target = ref<Offer>(),
  operation = ref('')
const draft = ref<Boot>(clone(boot.value!))
const draftForSite = computed(() => configDrafts[site.value])
function pop(name: string) {
  reason.value = ''
  show(name)
}
function person(u: Account) {
  who.value = clone(u)
  pop('修改权限')
}
function newPlace() {
  venue.value = { campus: site.value, place: '', floor: '', stall: '', windowId: '' }
  pop('添加窗口')
}
function dishFor(w: Place) {
  return offers.value.find((o) => o.windowId === w.windowId)
}
function openWindow(w: Place) {
  const o = dishFor(w)
  if (!o) return
  target.value = clone(o)
  operation.value = o.status.startsWith('窗口') ? '窗口复业' : '窗口暂停'
  pop('窗口营业变更')
}
function withdraw(o: Offer, flag = false) {
  target.value = clone(o)
  pop(flag ? '举报错图' : '撤回图片')
}
function invalid(s: string) {
  modalError.value = s
}
function apply() {
  const msg = reason.value.trim()
  if (!msg) return invalid('请填写操作原因')
  if (drawer.value === '窗口营业变更' && target.value) {
    const row = clone(target.value)
    confirmAction('确认提交窗口申请？', '影响该窗口下所有菜品，复业后必须逐菜核实。', () =>
      requestChange(operation.value, { ...row, status: operation.value }, msg),
    )
    return
  }
  if (usesService) return
  if (drawer.value === '举报错图' && target.value?.media) {
    const row = { ...clone(target.value), media: null }
    confirmAction('提交错图举报？', '等待其他维护者复核，采纳后此位置将显示缺图。', () =>
      requestChange(photoOp, row, '错图举报 · ' + msg),
    )
    return
  }
  const v = venue.value,
    u = who.value
  if (drawer.value === '修改权限' && u?.role === 'maintainer' && !u.scopes.length)
    return invalid('维护者至少需要一个校区')
  if (drawer.value === '添加窗口' && v) {
    v.place = v.place.trim()
    v.floor = v.floor.trim()
    v.stall = v.stall.trim()
    if (!v.place.trim() || !v.floor.trim() || !v.stall.trim()) return invalid('请填写完整场所信息')
    if (sites.value.some((t) => t.place === v.place && t.floor === v.floor && t.stall === v.stall))
      return invalid('该窗口已存在')
  }
  confirmAction('确认' + drawer.value + '？', msg, () => {
    if (drawer.value === '修改权限' && u) {
      const old = users.value.find((t) => t.user === u.user)
      if (!old || old.user === actor.value?.user || actor.value?.role !== 'admin')
        return invalid('不可修改自己或无权限')
      if (u.role !== 'maintainer') u.scopes = []
      const scope = (a: Account) => [role(a), ...a.scopes, a.enabled ? '启用' : '停用'].join(' · ')
      if (scope(old) === scope(u)) return invalid('权限未改变')
      record('修改账号权限', u.user, scope(old), scope(u), msg)
      Object.assign(old, clone(u))
    } else if (drawer.value === '添加窗口' && v) {
      scene.value.windows.push({ ...v, windowId: crypto.randomUUID() })
      scene.value.boot.catalog_version++
      record('添加窗口', v.place + ' ' + v.stall, '未收录', v.floor, msg)
    } else if (drawer.value === '撤回图片' && target.value) {
      const o = offers.value.find((x) => x.id === target.value?.id)
      if (!o?.media) return invalid('图片已撤回')
      record('撤回图片', o.name, o.media.kind, '缺图', msg, { version: ++scene.value.boot.media_version })
      o.media = null
      o.revision = ++scene.value.boot.catalog_version
    }
    show('')
    report('已记录变更')
  })
}
function configText(b: Boot) {
  return (
    '默认 ¥' +
    b.defaultBudget +
    ' / 推荐 ' +
    b.topN +
    ' 道 / 收藏权重 ' +
    b.weights.favorite +
    ' / ' +
    b.tags.join('、') +
    ' / ' +
    (b.announcement || '无公告')
  )
}
function save() {
  if (usesService || !actor.value || !canEdit.value || !boot.value || draftForSite.value) return
  const b = draft.value
  if (
    !reason.value.trim() ||
    !b.tags.length ||
    !Number.isInteger(b.topN) ||
    b.topN < 1 ||
    b.topN > 10 ||
    !Number.isInteger(b.weights.favorite) ||
    Math.abs(b.weights.favorite) > 10
  )
    return invalid('请检查参数并填写理由')
  if (configText(b) === configText(boot.value)) return invalid('请先更改配置')
  confirmAction('提交配置草稿？', configText(b), () => {
    configDrafts[site.value] = {
      by: actor.value!.user,
      base: b.config_version,
      settings: clone(b),
      reason: reason.value,
    }
    record('提交配置草稿', site.value, configText(boot.value!), configText(b), reason.value)
    modalError.value = ''
    report('草稿等待其他维护者复核')
  })
}
function publish(yes: boolean) {
  if (usesService || !canEdit.value) return
  const d = draftForSite.value,
    b = scene.value.boot
  if (!d || (yes && (d.by === actor.value?.user || d.base !== b.config_version)))
    return invalid('不能自审或基准已变化')
  confirmAction(yes ? '确认发布配置？' : '撤回此草稿？', configText(d.settings), () => {
    const prior = clone(b)
    if (yes)
      Object.assign(b, {
        topN: d.settings.topN,
        tags: d.settings.tags,
        defaultBudget: d.settings.defaultBudget,
        weights: d.settings.weights,
        announcement: d.settings.announcement,
        config_version: b.config_version + 1,
      })
    record(yes ? '发布配置' : '撤回草稿', site.value, configText(prior), configText(b), d.reason, {
      version: b.config_version,
      priorConfig: yes ? prior : undefined,
    })
    delete configDrafts[site.value]
    draft.value = clone(b)
    reason.value = ''
    report(yes ? '已发布配置' : '草稿已撤回')
  })
}
function resetFilter() {
  filter.value = '全部'
  query.value = ''
}
</script>
<template>
  <section v-if="page === '运营配置' && boot" class="card config">
    <div class="card-title">
      <h2>推荐与筛选</h2>
      <em>v{{ boot.config_version }}</em>
    </div>

    <div v-if="draftForSite" class="notice">
      <b>{{ draftForSite.by }} 的草稿 · 基准 v{{ draftForSite.base }}</b>
      <p>生效中　{{ configText(boot) }}</p>
      <p>拟变更　{{ configText(draftForSite.settings) }}</p>
      <p>原因　{{ draftForSite.reason }}</p>
      <button v-if="draftForSite.by === actor?.user" class="btn" @click="publish(false)">撤回草稿</button>
      <button v-else class="btn solid" @click="publish(true)">复核并发布</button>
    </div>
    <fieldset :disabled="usesService || !!draftForSite">
      <div class="form-grid">
        <label
          >默认预算（元）<select v-model="draft.defaultBudget">
            <option v-for="v in boot.budgets" :value="v" :key="v">{{ v }}</option>
          </select></label
        >
        <label>推荐数量<input v-model.number="draft.topN" type="number" min="1" max="10" /></label>
        <label
          >收藏权重<input v-model.number="draft.weights.favorite" type="number" min="-10" max="10"
        /></label>
      </div>
      <h3>口味筛选</h3>
      <div class="actions">
        <label class="check" v-for="t in boot.tags" :key="t"
          ><input v-model="draft.tags" type="checkbox" :value="t" />{{ t }}</label
        >
      </div>
      <label>校区公告<textarea rows="3" v-model="draft.announcement" maxlength="140"></textarea></label>
      <label v-if="!usesService">调整理由<input maxlength="160" v-model="reason" /></label>
    </fieldset>
    <p class="warning" v-if="modalError">{{ modalError }}</p>
    <button v-if="!usesService && !draftForSite" class="btn solid" @click="save">提交草稿</button>
    <p v-if="!usesService">由另一位同校区维护者发布。已发布的版本可在操作日志中回退。</p>
  </section>
  <section v-else class="card management">
    <div class="card-title">
      <h2>{{ titles[page] }}</h2>
      <em v-if="!showingQueue">{{ total }}</em>
      <div class="spacer" />
      <label v-if="!showingQueue" class="search"
        ><Search :size="16" /><input
          v-model="query"
          :placeholder="page === '操作日志' ? '搜索操作、对象或编号' : '搜索名称或位置'"
      /></label>
      <button v-if="page === '食堂与窗口' && !usesService" class="btn solid" @click="newPlace">
        <Plus />添加窗口
      </button>
    </div>
    <div v-if="page === '图片管理' || page === '用户权限'" class="tabs">
      <button
        v-for="t in page === '图片管理'
          ? ['全部', '待审核', ...(usesService ? ['申请记录'] : []), '缺图', '已绑定']
          : ['全部', '学生', '目录维护者', '账号管理员']"
        :key="t"
        :class="{ on: filter === t }"
        @click="filter = t"
      >
        {{ t }}
      </button>
    </div>
    <MediaSubmission v-if="usesService && page === '图片管理'" ref="submission" />
    <AdminQueue v-if="showingQueue" :key="filter" />
    <template v-else>
      <p class="notice" v-if="!usesService && page === '用户权限'">
        模拟账号管理员只管理角色、校区授权与停用状态。不能查看学生个人数据或审核目录。
      </p>
      <div v-if="!total" class="empty">
        <Search />暂无符合条件的数据<button class="link" @click="resetFilter">清除筛选</button>
      </div>
      <div v-else class="scroll">
        <table v-if="page === '食堂与窗口'">
          <thead>
            <tr>
              <th>校区</th>
              <th>食堂</th>
              <th>楼层</th>
              <th>窗口</th>
              <th>菜品数</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(w, n) in subset(venues)" :key="n">
              <td>{{ w.campus }}</td>
              <td>{{ w.place }}</td>
              <td>{{ w.floor || '未核实' }}</td>
              <td>{{ w.stall || '待核实' }}</td>
              <td>{{ w.windowId ? offers.filter((o) => o.windowId === w.windowId).length : '—' }}</td>
              <td>
                <button
                  class="link"
                  :disabled="!w.windowId || !dishFor(w) || (usesService && meal !== boot?.currentPeriod)"
                  @click="openWindow(w)"
                >
                  {{ !w.windowId ? '窗口待核实' : dishFor(w) ? '变更营业状态' : '待添加菜品' }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <table v-if="page === '图片管理' && filter === '待审核'">
          <thead>
            <tr>
              <th>菜品</th>
              <th>绑定位置</th>
              <th>类型</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="x in subset(images)" :key="x.id">
              <td>
                <span class="dish"><Photo :media="x.item.media || x.old?.media" />{{ x.item.name }}</span>
              </td>
              <td>{{ x.item.place }} · {{ x.item.stall }} · {{ x.item.spec }}</td>
              <td>{{ x.item.media?.kind || '错图举报' }}</td>
              <td><button class="link" @click="emit('inspect', x)">审核详情</button></td>
            </tr>
          </tbody>
        </table>
        <table v-if="page === '图片管理' && filter !== '待审核'">
          <thead>
            <tr>
              <th>图片与菜品</th>
              <th>绑定位置</th>
              <th>状态</th>
              <th>来源 / 作者</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="o in subset(media)" :key="o.id">
              <td>
                <button class="dish" @click="emit('detail', o)">
                  <Photo :media="o.media" />{{ o.name }}
                </button>
              </td>
              <td>{{ o.place }} · {{ o.stall }} · {{ o.spec }}</td>
              <td>{{ o.media?.kind || '缺图' }}</td>
              <td>{{ o.media?.author || '—' }}</td>
              <td>
                <button class="link" @click="emit('detail', o)">查看</button>
                <button v-if="usesService" class="link" @click="submission?.open(o)">上传实拍</button>
                <button v-if="usesService && o.media" class="link" @click="submission?.open(o, true)">
                  错图反馈</button
                ><template v-if="!usesService"
                  ><button class="link" @click="emit('editImage', o)">投稿</button
                  ><button v-if="o.media" class="link" @click="withdraw(o, true)">举报</button
                  ><button v-if="o.media" class="link red-text" @click="withdraw(o)">撤回</button></template
                >
              </td>
            </tr>
          </tbody>
        </table>
        <table v-if="page === '用户权限'">
          <thead>
            <tr>
              <th>账号标识</th>
              <th>角色</th>
              <th>管理校区</th>
              <th>状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="u in subset(people)" :key="u.user">
              <td>{{ u.user }}</td>
              <td>{{ role(u) }}</td>
              <td>{{ u.scopes.join('、') || '—' }}</td>
              <td>{{ u.enabled ? '启用' : '已停用' }}</td>
              <td>
                <button class="link" :disabled="u.user === actor?.user" @click="person(u)">修改权限</button>
              </td>
            </tr>
          </tbody>
        </table>
        <table v-if="page === '操作日志'">
          <thead>
            <tr>
              <th>日期与时间</th>
              <th>操作</th>
              <th>对象</th>
              <th>操作人</th>
              <th>修订</th>
              <th>详情</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(e, n) in subset(logs)" :key="n">
              <td>
                {{ new Date(e.at).toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai' }) }}
                {{ time(e.at) }}
              </td>
              <td>{{ e.label }}</td>
              <td>{{ e.target }}</td>
              <td>{{ e.actor }}</td>
              <td>v{{ e.version }}</td>
              <td>
                <button class="link" @click="emit('history', e)">
                  {{ e.previous || e.priorConfig ? '追踪与回退' : '查看记录' }}<ChevronRight :size="14" />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="total" class="pager">
        共 {{ total }} 条<ElPagination
          v-model:current-page="index"
          layout="prev,pager,next"
          background
          :page-size="limit"
          :total="total"
          size="small"
        />
      </div>
    </template>
  </section>
  <ElDrawer
    :model-value="['修改权限', '添加窗口', '窗口营业变更', '撤回图片', '举报错图'].includes(drawer)"
    :title="drawer"
    size="min(440px, 100%)"
    @close="show('')"
  >
    <template v-if="drawer === '修改权限' && who">
      <h2>{{ who.user }}</h2>
      <label
        >角色<select v-model="who.role">
          <option value="student">学生</option>
          <option value="maintainer">目录维护者</option>
          <option value="admin">账号管理员</option>
        </select></label
      >
      <div class="actions" v-if="who.role === 'maintainer'">
        <label class="check" v-for="s in boot?.campuses" :key="s"
          ><input type="checkbox" v-model="who.scopes" :value="s" />{{ s }}</label
        >
      </div>
      <label class="check"><input type="checkbox" v-model="who.enabled" />启用账号</label>
    </template>
    <template v-if="drawer === '添加窗口' && venue">
      <p>{{ site }}校区</p>
      <label>食堂<input v-model="venue.place" maxlength="80" /></label
      ><label>楼层<input v-model="venue.floor" maxlength="30" /></label
      ><label>窗口<input v-model="venue.stall" maxlength="80" /></label>
    </template>
    <template v-if="drawer === '窗口营业变更' && target"
      ><h2>{{ target.place }} · {{ target.stall }}</h2>
      <label
        >营业变更<select v-model="operation">
          <option>窗口暂停</option>
          <option>窗口关闭</option>
          <option v-if="target.status.startsWith('窗口')">窗口复业</option>
        </select></label
      ></template
    >
    <template v-if="['撤回图片', '举报错图'].includes(drawer) && target"
      ><h2>{{ target.name }} · {{ target.place }}</h2>
      <Photo class="large" :media="target.media"
    /></template>
    <label>操作原因<input v-model="reason" maxlength="160" /></label>
    <p v-if="modalError" class="warning">{{ modalError }}</p>
    <template #footer><button class="btn solid" @click="apply">确认提交</button></template>
  </ElDrawer>
</template>
