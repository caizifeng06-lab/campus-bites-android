<script setup lang="ts">
import { ref, computed, watch } from 'vue'
const production = __LIVE__
import { ElConfigProvider, ElDrawer, ElPagination, ElMessage } from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import {
  LayoutDashboard,
  ChartColumn,
  Network,
  MessageSquareText,
  Store,
  Utensils,
  ClipboardCheck,
  SlidersHorizontal,
  Image as ImageIcon,
  UsersRound,
  ScrollText,
  ChevronDown,
  ChevronRight,
  Bell,
  MapPin,
  RefreshCw,
  FlaskConical,
  LogOut,
  CircleHelp,
  Sun,
  Plus,
  Smartphone,
  Search,
  PanelLeft,
  TimerReset,
  ClipboardList,
  ArrowRight,
  Check,
  CalendarDays,
  WifiOff,
  ChefHat,
  CheckCircle2,
  CircleX,
  ArrowUpRight,
  ArrowDownRight,
  Eye,
  EyeOff,
} from 'lucide-vue-next'
import {
  actor,
  site,
  meal,
  periods,
  photos,
  users,
  login,
  signOut,
  refresh,
  boot,
  changes,
  offers,
  page,
  go,
  show,
  drawer,
  pending,
  entries,
  pendingPhotos,
  managesUsers,
  summary,
  service,
  query,
  filter,
  index,
  limit,
  isAdmin,
  busy,
  error,
  demoReset,
} from './store'
import { time, price, describe, reviewType, photoOp, reviewable, clone, type Change } from './domain'
import Spark from './Spark.vue'
import Photo from './Photo.vue'
import Dialogs from './Dialogs.vue'
import NearbyOffers from './NearbyOffers.vue'
import AdminQueue from './AdminQueue.vue'
import AdminConfig from './AdminConfig.vue'
import Management from './Management.vue'

const usesService = __SERVICE__ === true
const collapsed = ref(false),
  profile = ref(false),
  navOpen = ref(false)
const username = ref(''),
  password = ref(''),
  loginError = ref(''),
  logging = ref(false),
  visible = ref(false)
const dialogs = ref<InstanceType<typeof Dialogs>>()
const nav = [
  {
    group: '概览',
    links: [
      { label: '工作台', icon: LayoutDashboard },
      ...(usesService ? [{ label: '窗口热度', icon: ChartColumn }] : []),
    ],
  },
  {
    group: '菜单管理',
    links: [
      { label: '食堂与窗口', icon: Store },
      ...(usesService ? [{ label: '目录层级', icon: Network }] : []),
      { label: '菜品管理', icon: Utensils },
      { label: '当餐供应', icon: ChefHat },
      ...(usesService ? [{ label: '周边商家', icon: Store }] : []),
    ],
  },
  {
    group: '内容审核',
    links: [
      { label: '纠错审核', icon: ClipboardCheck },
      { label: '图片管理', icon: ImageIcon },
      ...(usesService ? [{ label: '评价审核', icon: MessageSquareText }] : []),
    ],
  },
  {
    group: '系统管理',
    links: [
      { label: '用户权限', icon: UsersRound },
      { label: '运营配置', icon: SlidersHorizontal },
      { label: '操作日志', icon: ScrollText },
    ],
  },
]
const navigation = computed(() =>
  nav
    .map((group) => ({
      ...group,
      links: group.links.filter((l) =>
        isAdmin.value
          ? ['操作日志', '用户权限'].includes(l.label)
          : l.label !== '用户权限' || !usesService || managesUsers.value,
      ),
    }))
    .filter((g) => g.links.length),
)
function openPage(p: string) {
  navOpen.value = false
  profile.value = false
  if (p === '用户权限' && !managesUsers.value) {
    show('identity')
    return
  }
  go(p)
}
const currentGroup = computed(() => nav.find((g) => g.links.some((l) => l.label === page.value))?.group)

const corrections = computed(() => pending.value.filter((x) => x.operation !== photoOp))
function countFor(p: string) {
  return p === '纠错审核' ? corrections.value.length : p === '图片管理' ? (pendingPhotos.value ?? 0) : 0
}
const distribution = computed(() => [
  { label: '供应中', color: '#098469', n: offers.value.filter((o) => o.status === '供应').length },
  { label: '已售罄', color: '#f5ae49', n: offers.value.filter((o) => o.status === '售罄').length },
  { label: '待核实', color: '#84bde8', n: offers.value.filter((o) => o.status === '待核实').length },
  {
    label: '已暂停',
    color: '#c8d3d5',
    n: offers.value.filter((o) => !['供应', '售罄', '待核实'].includes(o.status)).length,
  },
])
const segments = computed(() => {
  let last = 0
  return distribution.value.map((d) => {
    const start = last
    last += (100 * d.n) / (offers.value.length || 1)
    return { ...d, start, span: Math.max(0, last - start - 0.85) }
  })
})
const metrics = computed(() => [
  {
    text: '菜品总数',
    value: offers.value.length,
    icon: Utensils,
    color: '#00866a',
    series: [9, 14, 13, 21, 17, 26, 23, 30, 25, 29, 27, 36, 39],
    hint: '较昨日',
    trend: '+ 6',
    link: '菜品管理',
  },
  {
    text: '当餐供应',
    value: distribution.value[0].n,
    icon: ChefHat,
    color: '#4286e4',
    series: [6, 14, 10, 16, 22, 18, 26, 24, 34, 29, 32, 29, 40],
    hint: '供应率',
    trend: Math.round((distribution.value[0].n * 100) / (offers.value.length || 1)) + '%',
    link: '当餐供应',
  },
  {
    text: '待审纠错',
    value: corrections.value.length,
    icon: ClipboardCheck,
    color: '#e58b24',
    series: [20, 27, 17, 20, 13, 26, 34, 23, 27, 16, 21, 11, 15],
    hint: '较昨日',
    trend: '− 3',
    link: '纠错审核',
  },
  {
    text: '待审图片',
    value: pendingPhotos.value ?? '—',
    icon: ImageIcon,
    color: '#8a70de',
    series: [8, 15, 11, 21, 18, 29, 21, 33, 24, 20, 27, 23, 32],
    hint: '较昨日',
    trend: '+ 2',
    link: '图片管理',
  },
])
const isHome = computed(() => page.value === '工作台')
const isReview = computed(() => page.value === '纠错审核')
const onMenu = computed(() => ['菜品管理', '当餐供应'].includes(page.value))
const tabs = computed(() =>
  isHome.value
    ? ['全部', '价格纠错', ...(usesService ? ['窗口变更', '新增菜品'] : ['图片审核']), '供应变更']
    : isReview.value
      ? ['全部', '待审核', '已采纳', '已驳回', '版本冲突']
      : ['全部', '供应', '待核实', '售罄', '暂停供应'],
)
const search = (s: string) => s.toLowerCase().includes(query.value.trim().toLowerCase())
const queue = computed(() =>
  (isHome.value ? pending.value : changes.value.filter((x) => x.operation !== photoOp)).filter(
    (x) =>
      (filter.value === '全部' || filter.value === (isHome.value ? reviewType(x.operation) : x.result)) &&
      search([x.item.name, x.item.place, x.item.stall, x.id, x.operation].join(' ')),
  ),
)
const dishes = computed(() =>
  offers.value.filter(
    (o) =>
      (filter.value === '全部' ||
        (filter.value === '暂停供应'
          ? !['供应', '待核实', '售罄'].includes(o.status)
          : o.status === filter.value)) &&
      search([o.place, o.stall, o.name, o.spec].join(' ')),
  ),
)
const rows = computed(() => (onMenu.value ? dishes.value.length : queue.value.length))
function slice<T>(list: T[]) {
  return list.slice((index.value - 1) * limit, index.value * limit)
}
watch(rows, (n) => {
  if (index.value > Math.ceil(n / limit)) index.value = 1
})
watch(actor, () => {
  profile.value = false
  loginError.value = ''
  password.value = ''
  username.value = ''
})
async function submitLogin(name: string) {
  if (logging.value) return
  logging.value = true
  loginError.value = ''
  try {
    await login(name, password.value)
  } catch (e) {
    loginError.value = (e as Error).message
  } finally {
    visible.value = false
    logging.value = false
    password.value = ''
  }
}
async function openReview(x: Change) {
  if (!usesService) return dialogs.value?.inspect(clone(x))
  if (busy.value) return
  const who = actor.value,
    where = site.value,
    scope = meal.value
  busy.value = true
  try {
    const current = await service().detail(x.id)
    if (who === actor.value && where === site.value && scope === meal.value && current.item.campus === where)
      dialogs.value?.inspect({
        ...current,
        item: { ...current.item, media: x.item.media },
        old: current.old ? { ...current.old, media: x.old?.media } : null,
      })
  } catch (err) {
    if (who === actor.value) {
      await refresh()
      ElMessage.error((err as Error).message)
    }
  } finally {
    busy.value = false
  }
}
function toMetric(link: string) {
  go(link)
  if (link === '纠错审核') filter.value = '待审核'
  if (link === '当餐供应') filter.value = '供应'
  if (link === '图片管理') filter.value = '待审核'
}
function selectScope() {
  query.value = ''
  filter.value = '全部'
  refresh(true)
}
function badge(s: string) {
  if (['供应', '已采纳', '核实供应', '供应变更'].includes(s)) return 'green'
  if (s === '图片审核') return 'violet'
  if (['售罄', '已驳回', '版本冲突', '暂停供应'].includes(s)) return 'red'
  if (['待审核', '待核实', '新增菜品'].includes(s)) return 'orange'
  return 'blue'
}
function env() {
  if (usesService) return show('help')
  show('identity')
}
const dateLabel = computed(() => {
  const day = boot.value?.day
  return day ? day.replace(/-/g, '.') + '  周' + '日一二三四五六'[new Date(day + 'T00:00:00').getDay()] : ''
})
function toggleSide() {
  if (window.innerWidth < 900) navOpen.value = !navOpen.value
  else collapsed.value = !collapsed.value
}
function fakeOffline() {
  if (usesService) return
  show('')
  error.value = '模拟网络中断，无法获取最新数据。'
}
function closeMenus() {
  profile.value = false
  navOpen.value = false
}
function resetFilter() {
  query.value = ''
  filter.value = '全部'
}
function viewStatus(i: number) {
  go('当餐供应')
  filter.value = ['供应', '售罄', '待核实', '暂停供应'][i]
}
function expireDemo() {
  if (usesService) return
  signOut()
  error.value = '模拟会话已过期，请重新登录'
}
</script>

<template>
  <ElConfigProvider :locale="zhCn">
    <div
      class="shell"
      :class="{ collapsed, 'nav-open': navOpen }"
      v-if="actor"
      @click="profile = false"
      @keydown.esc="closeMenus"
    >
      <div v-if="navOpen" class="shade" @click="navOpen = false" />
      <aside>
        <div class="brand">
          <img src="/brand.svg" alt="" />
          <div><b>食间</b><span>CampusBites</span></div>
        </div>
        <nav>
          <section v-for="g in navigation" :key="g.group">
            <small>{{ g.group }}</small>
            <button
              v-for="l in g.links"
              :key="l.label"
              :title="l.label"
              :class="{ active: l.label === page }"
              @click="openPage(l.label)"
            >
              <component :is="l.icon" :size="19" /><span>{{ l.label }}</span
              ><em v-if="countFor(l.label)">{{ countFor(l.label) }}</em>
            </button>
          </section>
        </nav>
        <div class="sidebar-bottom">
          <img class="scene" src="/scene.svg" alt="" />
          <button title="使用帮助" @click="show('help')">
            <CircleHelp :size="18" /><span>使用帮助</span><small>v0.6.0</small>
          </button>
        </div>
      </aside>
      <div class="body">
        <header>
          <button class="icon burger" @click="toggleSide" aria-label="展开或收起导航">
            <PanelLeft :size="19" />
          </button>
          <span class="crumb"
            >管理控制台 <ChevronRight :size="14" /> {{ currentGroup }} <ChevronRight :size="14" /></span
          ><b>{{ page }}</b>
          <div class="spacer" />
          <button class="environment" :class="{ lab: usesService }" @click="env">
            <MapPin v-if="usesService" :size="14" /><FlaskConical v-else :size="14" />{{
              production ? '正式环境' : usesService ? '校区管理' : '模拟数据'
            }}
          </button>
          <button
            v-if="!isAdmin"
            :disabled="busy"
            class="icon notify"
            @click="show('notifications')"
            aria-label="查看待办"
          >
            <Bell :size="19" /><i v-if="pending.length" />
          </button>
          <div class="user-box">
            <button class="identity" @click.stop="profile = !profile" aria-label="账号菜单">
              <span class="avatar">{{ actor.user[0] }}</span><span class="profile-label"
                >{{ actor.user }}<small>{{ isAdmin ? '账号管理员' : '目录维护者' }}</small></span
              ><ChevronDown :size="15" />
            </button>
            <div v-if="profile" class="popover">
              <button v-if="!usesService" @click="show('identity')"><UsersRound />切换模拟角色</button>
              <button @click="show('help')"><CircleHelp />使用帮助</button>
              <button :disabled="busy" @click="signOut"><LogOut />退出登录</button>
            </div>
          </div>
        </header>
        <main>
          <div class="toolbar">
            <h1>{{ page }}</h1>
            <span v-if="!isAdmin" class="date"><CalendarDays :size="15" />{{ dateLabel }}</span>
            <div class="spacer" />
            <template v-if="!isAdmin">
              <label class="pick"
                ><MapPin /><select aria-label="校区" v-model="site" :disabled="busy" @change="selectScope">
                  <option v-for="c in actor.scopes" :key="c" :value="c">{{ c }}校区</option></select
                ><ChevronDown
              /></label>
              <label class="pick"
                ><Sun /><select aria-label="餐次" v-model="meal" :disabled="busy" @change="selectScope">
                  <option v-for="m in periods" :key="m">{{ m }}</option></select
                ><ChevronDown
              /></label>
              <button
                class="btn square"
                aria-label="刷新数据"
                title="刷新数据"
                @click="refresh(true)"
                :disabled="busy"
              >
                <RefreshCw :size="16" :class="{ spin: busy }" />
              </button>
              <button
                v-if="(isHome || isReview) && !usesService"
                class="btn solid"
                @click="dialogs?.mobile()"
              >
                <Smartphone :size="16" />手机端模拟
              </button>
              <button
                v-if="page === '菜品管理'"
                :disabled="usesService && meal !== boot?.currentPeriod"
                class="btn solid"
                @click="dialogs?.edit()"
              >
                <Plus :size="17" />新增菜品
              </button>
            </template>
          </div>
          <div v-if="error" class="card empty">
            <WifiOff />{{ error }}<button class="btn" @click="refresh(true)">重新加载</button>
          </div>
          <div v-else-if="!boot" class="card empty"><RefreshCw class="spin" />正在加载</div>
          <template v-else>
            <p class="notice" v-if="usesService && meal !== boot.currentPeriod">
              当前餐次为{{ boot.currentPeriod }}，其他餐次仅供查看。切换至当前餐次后再提交变更。
            </p>
            <div v-if="isHome" class="metrics">
              <button class="card metric" v-for="(m, i) in metrics" :key="m.text" @click="toMetric(m.link)">
                <div>
                  <span class="metric-icon" :style="{ background: m.color + '17', color: m.color }"
                    ><component :is="m.icon" :size="19" /></span
                  >{{ m.text }}
                </div>
                <strong>{{ m.value }}</strong>
                <small v-if="!usesService"
                  >{{ m.hint }}
                  <b :class="{ down: i === 2 }"
                    ><component v-if="i !== 1" :is="i === 2 ? ArrowDownRight : ArrowUpRight" :size="14" />{{
                      m.trend
                    }}</b
                  ></small
                >
                <small v-else>{{ ['校内供给', '当餐已核实', '本餐待处理', '本校区待处理'][i] }}</small>
                <Spark v-if="!usesService" :color="m.color" :series="m.series" />
              </button>
            </div>
            <div :class="{ workspace: isHome }" v-if="isHome || isReview || onMenu">
              <section class="card queue" :class="{ full: !isHome }">
                <div class="card-title">
                  <h2>
                    {{
                      isHome
                        ? '待处理申请'
                        : isReview
                          ? '纠错申请'
                          : page === '菜品管理'
                            ? '菜品目录'
                            : '供应清单'
                    }}
                  </h2>
                  <em>{{ isHome ? pending.length : rows }}</em>
                  <div class="spacer" />
                  <button v-if="isHome" class="link" @click="go('纠错审核')">
                    全部纠错 <ChevronRight :size="15" />
                  </button>
                  <label v-else class="search"
                    ><Search :size="16" /><input v-model="query" placeholder="搜索菜品、食堂或窗口"
                  /></label>
                </div>
                <div class="tabs">
                  <button
                    :class="{ on: filter === tab }"
                    v-for="tab in tabs"
                    :key="tab"
                    @click="filter = tab"
                  >
                    {{ tab }}
                  </button>
                </div>
                <div v-if="!rows" class="empty">
                  <ClipboardList />暂无符合条件的数据<button class="link" @click="resetFilter">
                    清除筛选
                  </button>
                </div>
                <div v-else class="scroll">
                  <table v-if="!onMenu">
                    <thead>
                      <tr>
                        <th>菜品信息</th>
                        <th>申请类型</th>
                        <th>申请内容</th>
                        <th>提交时间</th>
                        <th v-if="!isHome">状态</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="x in slice(queue)" :key="x.id">
                        <td>
                          <button class="dish" @click="openReview(x)">
                            <Photo
                              :media="x.item.media || (x.operation === photoOp ? x.old?.media : null)"
                            /><span
                              >{{ x.item.name
                              }}<small>{{ x.item.place }} · {{ x.item.stall || '未分窗' }}</small></span
                            >
                          </button>
                        </td>
                        <td>
                          <span class="pill" :class="badge(reviewType(x.operation))">{{
                            reviewType(x.operation)
                          }}</span>
                        </td>
                        <td class="change-text">
                          <template v-if="x.operation === '价格变更'"
                            ><span class="strike">{{ price(x.old?.price) }}</span> <ArrowRight :size="13" />
                            <b>{{ price(x.item.price) }}</b></template
                          ><template v-else>{{ describe(x) }}</template>
                        </td>
                        <td class="muted">{{ time(x.at) }}</td>
                        <td v-if="!isHome">
                          <span class="pill" :class="badge(x.result)">{{ x.result }}</span>
                        </td>
                        <td>
                          <button class="link" @click="openReview(x)">
                            {{ reviewable(actor, x) ? '审核' : '详情' }}<ChevronRight :size="14" />
                          </button>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                  <table v-else>
                    <thead>
                      <tr>
                        <th>菜品 / 规格</th>
                        <th>位置</th>
                        <th>价格</th>
                        <th>状态</th>
                        <th>修订</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="o in slice(dishes)" :key="o.id">
                        <td>
                          <button class="dish" @click="dialogs?.detail(o)">
                            <Photo :media="o.media" /><span
                              >{{ o.name }}<small>{{ o.spec || '未注明' }}</small></span
                            >
                          </button>
                        </td>
                        <td>{{ o.place }} {{ o.floor }} · {{ o.stall || '未分窗' }}</td>
                        <td>{{ price(o.price) }}</td>
                        <td>
                          <span class="pill" :class="badge(o.status)">{{ o.status }}</span>
                        </td>
                        <td>v{{ o.revision }}</td>
                        <td>
                          <button
                            class="link"
                            :disabled="usesService && meal !== boot.currentPeriod"
                            @click="dialogs?.edit(o, page === '当餐供应')"
                          >
                            {{ page === '菜品管理' ? '提交变更' : '调整供应' }}
                          </button>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <div v-if="rows" class="pager">
                  <span>共 {{ rows }} 条</span
                  ><ElPagination
                    v-model:current-page="index"
                    size="small"
                    background
                    layout="prev,pager,next"
                    :pager-count="5"
                    :page-size="limit"
                    :total="rows"
                  />
                </div>
              </section>
              <div class="side" v-if="isHome">
                <section class="card supply">
                  <div class="card-title">
                    <h2>当餐供应分布</h2>
                    <div class="spacer" />
                    <button class="link" @click="go('当餐供应')">详情 <ChevronRight :size="14" /></button>
                  </div>
                  <div class="ring-row">
                    <div class="ring">
                      <svg viewBox="0 0 120 120" aria-hidden="true">
                        <circle
                          v-for="s in segments"
                          :key="s.label"
                          r="50"
                          cx="60"
                          cy="60"
                          pathLength="100"
                          fill="none"
                          :stroke="s.color"
                          stroke-width="15"
                          :stroke-dasharray="s.span + ' ' + (100 - s.span)"
                          :stroke-dashoffset="-s.start"
                          transform="rotate(-90 60 60)"
                        />
                      </svg>
                      <div>
                        <b>{{ offers.length }}</b><small>菜品总数</small>
                      </div>
                    </div>
                    <div class="legend">
                      <button v-for="(d, i) in distribution" :key="d.label" @click="viewStatus(i)">
                        <i :style="{ background: d.color }" />{{ d.label }}<b>{{ d.n }}</b>
                      </button>
                    </div>
                  </div>
                </section>
                <section class="card recent">
                  <div class="card-title">
                    <h2>最近动态</h2>
                    <div class="spacer" />
                    <button class="link" @click="go('操作日志')">查看全部 <ChevronRight :size="14" /></button>
                  </div>
                  <div class="empty" v-if="!entries.length">暂无动态</div>
                  <button
                    class="event"
                    v-for="(log, n) in entries.slice(0, 5)"
                    :key="n"
                    @click="dialogs?.history(log)"
                  >
                    <span
                      :class="[
                        'event-icon',
                        log.label.includes('驳回')
                          ? 'orange'
                          : log.label.includes('图片')
                            ? 'violet'
                            : log.label.includes('提交')
                              ? 'blue'
                              : 'green',
                      ]"
                      ><component
                        :is="
                          log.label.includes('图片')
                            ? ImageIcon
                            : log.label.includes('驳回')
                              ? CircleX
                              : log.label.includes('提交')
                                ? ClipboardList
                                : CheckCircle2
                        "
                        :size="16"
                    /></span>
                    <span
                      >{{ log.label }}<small>{{ log.target }} · {{ log.actor }}</small></span
                    ><time>{{ time(log.at) }}</time>
                  </button>
                </section>
              </div>
            </div>
            <NearbyOffers
              v-else-if="usesService && page === '周边商家'"
              @detail="dialogs?.detail($event)"
              @edit="dialogs?.edit($event)"
            />
            <AdminConfig v-else-if="usesService && page === '运营配置'" />
            <AdminQueue
              v-else-if="
                usesService && ['窗口热度', '目录层级', '评价审核', '用户权限', '操作日志'].includes(page)
              "
              :key="page"
            />
            <Management
              v-else
              :key="page + '-' + site + '-' + meal"
              @inspect="openReview"
              @history="dialogs?.history($event)"
              @detail="dialogs?.detail($event)"
              @edit-image="dialogs?.image($event)"
            />
            <div v-if="!isAdmin" class="version">
              目录 v{{ boot.catalog_version }}　·　媒体 v{{ boot.media_version }}　·　配置 v{{
                boot.config_version
              }}
              <span>{{
                usesService
                  ? '当餐缺图 ' + summary?.missingImages + ' 道 · 全校区待审纠错 ' + summary?.pending + ' 项'
                  : '模拟数据 · 图片为同款参考 · 刷新浏览器恢复初始状态'
              }}</span>
            </div>
          </template>
        </main>
      </div>
      <Dialogs ref="dialogs" />
      <ElDrawer
        :model-value="['help', 'identity', 'notifications'].includes(drawer)"
        @close="show('')"
        :title="
          !usesService && drawer === 'identity' ? '模拟环境' : drawer === 'help' ? '使用帮助' : '待办提醒'
        "
        size="min(440px, 100%)"
      >
        <template v-if="drawer === 'notifications'">
          <button class="event" v-for="x in pending" :key="x.id" @click="openReview(x)">
            <ClipboardCheck /> {{ x.item.name }} · {{ x.operation }} <ChevronRight />
          </button>
          <p v-if="!pending.length">暂无待办</p>
        </template>
        <template v-if="!usesService && drawer === 'identity'">
          <p class="notice">此站仅用合成数据演示。切换角色保留本次演示进度，刷新浏览器将重置。</p>
          <h3>切换演示身份</h3>
          <button
            v-for="u in users.filter((x) => x.enabled && x.role !== 'student')"
            :key="u.user"
            class="event"
            @click="submitLogin(u.user)"
          >
            <span class="avatar">{{ u.user[0] }}</span><span
              >{{ u.user }} · {{ u.role === 'admin' ? '账号管理员' : '目录维护者'
              }}<small>{{ u.scopes.join('、') || '仅管理账号与授权' }}</small></span
            ><Check v-if="u.user === actor.user" />
          </button>
          <h3>异常演练</h3>
          <div class="actions">
            <button class="btn" @click="fakeOffline">模拟断网</button
            ><button class="btn" @click="expireDemo">模拟过期</button
            ><button class="btn" @click="demoReset"><TimerReset />重置演示</button>
          </div>
        </template>
        <template v-if="drawer === 'help'">
          <h3>价格纠错</h3>
          <p v-if="!usesService">
            点击「手机端模拟」提交价格纠错。在工作台找到新申请，核对原价、申请价和凭证，填写依据并确认。再次进入手机端模拟，点击刷新，比较目录与历史快照。
          </p>
          <p v-else>
            选择校区和餐次，打开待处理申请。对照原价、当前值、申请价和提交依据。若目录已变化，请先复核最新价签。
          </p>
          <p>
            <template v-if="production">当前操作会影响学生端。本人不能审核自己的申请。需要复核时请等待另一位获授权的维护者。</template>
            <template v-else>本人不能审核自己的申请。目录维护与账号授权分别由不同角色负责。审核发生冲突时保留旧申请，重读后重新提交。</template>
          </p>
          <button v-if="!usesService" class="btn" @click="show('identity')">切换角色与异常演练</button>
          <template v-if="!usesService"
            ><h3>演示照片与授权</h3>
            <p>同款参考，来自 Wikimedia Commons，未表示实际供餐。</p>
            <p v-for="p in photos" :key="p.url">
              <a :href="p.source" target="_blank" rel="noopener">{{ p.name }}</a> · {{ p.author }} ·
              <a :href="p.terms" target="_blank" rel="noopener">{{ p.license }}</a>
            </p></template
          >
        </template>
      </ElDrawer>
    </div>
    <div v-else class="login">
      <form class="card" @submit.prevent="submitLogin(username)">
        <img src="/brand.svg" width="50" alt="" />
        <h1>食间管理控制台</h1>
        <p>{{ production ? '正式环境 · 仅限授权维护者' : usesService ? '仅限授权维护者' : '模拟登录 · 选择身份即可体验，无需账号口令' }}</p>
        <p class="warning" v-if="loginError || error">{{ loginError || error }}</p>
        <template v-if="usesService">
          <label>维护账号<input v-model="username" required autocomplete="off" /></label>
          <label
            >登录口令
            <div class="password">
              <input
                v-model="password"
                required
                :type="visible ? 'text' : 'password'"
                autocomplete="off"
              /><button type="button" class="icon" aria-label="显示或隐藏口令" @click="visible = !visible">
                <component :is="visible ? EyeOff : Eye" />
              </button></div
          ></label>
          <button class="btn solid" :disabled="logging">登录</button>
        </template>
        <template v-else
          ><button
            type="button"
            class="btn"
            v-for="u in users.filter((x) => x.enabled && x.role !== 'student')"
            :key="u.user"
            @click="submitLogin(u.user)"
          >
            {{ u.user }} · {{ u.role === 'admin' ? '账号管理员' : '目录维护者' }}<ArrowRight /></button
        ></template>
      </form>
    </div>
  </ElConfigProvider>
</template>
