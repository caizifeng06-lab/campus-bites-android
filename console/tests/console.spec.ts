import { test, expect, type Page } from '@playwright/test'
import { randomUUID } from 'node:crypto'
import type { Offer } from '../src/domain'
const button = (p: Page, name: string) => p.getByRole('button', { name, exact: true }).first()
const open = (p: Page, name: string) => p.locator('nav').getByTitle(name).click()
const reason = (p: Page) => p.getByPlaceholder('填写可核对的事实，不含个人信息')
const drawer = (p: Page) => p.locator('.el-drawer:visible')
async function confirm(p: Page) {
  await button(p, '确认操作').click()
  await expect(drawer(p)).toHaveCount(0)
}
async function judge(p: Page, yes = true) {
  await reason(p).fill(yes ? '窗口价签已核实' : '证据缺失')
  await button(p, yes ? '审核通过' : '驳回').click()
  await confirm(p)
}
async function switchRole(p: Page, user: string) {
  await p.locator('.environment').click()
  await drawer(p)
    .getByRole('button', { name: new RegExp(user) })
    .click()
  await expect(p.locator('.identity')).toContainText(user)
}
test('价格纠错、刷新、历史与反向申请', async ({ page: p }) => {
  await p.goto('/')
  await button(p, '手机端模拟').click()
  await p.getByPlaceholder('请输入新价格').fill('13.50')
  await reason(p).fill('窗口公示新价')
  await button(p, '提交价格纠错').click()
  await confirm(p)
  await button(p, '审核').click()
  await expect(drawer(p)).toContainText('¥13.50')
  await expect(drawer(p)).toContainText('¥12.00')
  await judge(p)
  await button(p, '手机端模拟').click()
  await expect(drawer(p)).toContainText('手机端报价 ¥12.00')
  await button(p, '刷新手机端').click()
  await expect(drawer(p)).toContainText('手机端报价 ¥13.50')
  await expect(drawer(p)).toContainText('历史消费快照（模拟） ¥12.00')
  await p.keyboard.press('Escape')
  await open(p, '操作日志')
  await button(p, '追踪与回退').click()
  await expect(drawer(p)).toContainText('窗口公示新价')
  await p.getByLabel('回退原因').fill('恢复原价')
  await button(p, '申请回退').click()
  await confirm(p)
  await open(p, '工作台')
  await p.locator('tbody tr').first().getByText('详情').click()
  await expect(drawer(p)).toContainText('不能审核本人申请')
})
test('拒绝空审核意见，并发改价不会覆盖', async ({ page: p }) => {
  await p.goto('/')
  await button(p, '审核').click()
  await button(p, '驳回').click()
  await expect(drawer(p)).toContainText('请填写审核依据')
  await button(p, '模拟并发').click()
  await judge(p)
  await open(p, '纠错审核')
  await button(p, '版本冲突').click()
  await expect(p.locator('tbody')).toContainText('版本冲突')
})
test('运营草稿必须双人发布，账号管理员独立授权', async ({ page: p }) => {
  await p.goto('/')
  await open(p, '运营配置')
  await p.getByLabel('校区公告').fill('本周新增夜宵窗口')
  await p.getByLabel('调整理由').fill('已核对营业时间')
  await button(p, '提交草稿').click()
  await confirm(p)
  await expect(button(p, '撤回草稿')).toBeVisible()
  await switchRole(p, '周宁')
  await expect(p.getByLabel('校区').locator('option')).toHaveCount(1)
  await open(p, '运营配置')
  await button(p, '复核并发布').click()
  await confirm(p)
  await expect(p.locator('.version')).toContainText('配置 v7')
  await open(p, '操作日志')
  await button(p, '追踪与回退').click()
  await p.getByLabel('回退原因').fill('演示回退')
  await button(p, '回退配置').click()
  await confirm(p)
  await switchRole(p, '林晓')
  await open(p, '运营配置')
  await button(p, '复核并发布').click()
  await confirm(p)
  await expect(p.locator('.version')).toContainText('配置 v8')
  await expect(p.getByLabel('校区公告')).not.toHaveValue('本周新增夜宵窗口')
  await switchRole(p, '陈悦')
  await expect(p.locator('nav')).not.toContainText('纠错审核')
  await button(p, '修改权限').click()
  await p.getByLabel('启用账号').uncheck()
  await p.getByLabel('操作原因').fill('测试停用')
  await button(p, '确认提交').click()
  await confirm(p)
  await expect(p.locator('tbody tr').first()).toContainText('已停用')
  await button(p, '账号菜单').click()
  await button(p, '退出登录').click()
  await expect(p.getByRole('button', { name: /林晓/ })).toHaveCount(0)
})
test('缺图、图片加载失败和撤回', async ({ page: p }) => {
  await p.goto('/')
  await open(p, '图片管理')
  await button(p, '撤回').click()
  await p.getByLabel('操作原因').fill('收到授权撤回')
  await button(p, '确认提交').click()
  await confirm(p)
  await expect(p.locator('tbody tr').first()).toContainText('缺图')
  await p.route('**/*.jpg', (r) => r.abort())
  await p.reload()
  await open(p, '菜品管理')
  await expect(p.locator('tbody img')).toHaveCount(0)
  await expect(p.locator('tbody [aria-label="暂无图片"]')).toHaveCount(6)
})
test('错图举报经另一人采纳后解绑，不能跨菜投稿', async ({ page: p }) => {
  await p.goto('/')
  await open(p, '图片管理')
  await button(p, '举报').click()
  await p.getByLabel('操作原因').fill('照片与价牌不符')
  await button(p, '确认提交').click()
  await confirm(p)
  await switchRole(p, '周宁')
  await open(p, '图片管理')
  await button(p, '待审核').click()
  await button(p, '审核详情').click()
  await expect(drawer(p)).toContainText('错图举报')
  await judge(p)
  await button(p, '全部').click()
  await expect(p.locator('tbody tr').first()).toContainText('缺图')
  await button(p, '投稿').click()
  await p.getByLabel('选择同款参考').selectOption({ label: '牛肉炒河粉' })
  await p.getByLabel('模拟拍摄日期').fill('2026-12-20')
  await p.getByLabel('授权核对说明').fill('公开授权')
  await button(p, '提交图片审核').click()
  await expect(drawer(p)).toContainText('不能跨菜品绑定')
})
test('新窗口与新增菜品、售罄、空搜索', async ({ page: p }) => {
  await p.goto('/')
  await open(p, '食堂与窗口')
  await button(p, '添加窗口').click()
  for (const [name, value] of [
    ['食堂', '新食堂'],
    ['楼层', '三楼'],
    ['窗口', '07 号窗口'],
    ['操作原因', '新窗口营业'],
  ]) {
    await drawer(p).getByLabel(name, { exact: true }).fill(value)
  }
  await button(p, '确认提交').click()
  await confirm(p)
  await open(p, '菜品管理')
  await button(p, '新增菜品').click()
  await p.getByLabel('食堂与窗口').selectOption({ label: '新食堂 三楼 07 号窗口' })
  await p.getByLabel('菜品名称').fill('新菜测试')
  await p.getByLabel('报价（元）').fill('9.9')
  await reason(p).fill('已核对价签')
  await button(p, '提交申请').click()
  await confirm(p)
  await switchRole(p, '周宁')
  await button(p, '审核').click()
  await judge(p)
  await open(p, '当餐供应')
  await expect(p.locator('tbody tr').first()).toContainText('新菜测试')
  await button(p, '调整供应').click()
  await p.getByLabel('变更类型').selectOption('售罄')
  await reason(p).fill('已售完')
  await button(p, '提交申请').click()
  await confirm(p)
  await switchRole(p, '林晓')
  await button(p, '审核').click()
  await judge(p)
  await open(p, '当餐供应')
  await button(p, '售罄').click()
  await expect(p.locator('tbody tr').first()).toContainText('新菜测试')
  await p.getByPlaceholder('搜索菜品、食堂或窗口').fill('没有这个菜')
  await expect(button(p, '清除筛选')).toBeVisible()
})
test('隔离 Python 服务 · 学生记餐、权限、网页审核、重新读价及驳回', async ({ page: p, request }) => {
  const base = 'http://127.0.0.1:18765'
  const api = async (path: string, token = '', data?: unknown, status = 200) => {
    const res = await request.fetch(base + path, {
      method: data ? 'POST' : 'GET',
      data,
      headers: token ? { Authorization: 'Bearer ' + token } : {},
    })
    const body = await res.json()
    expect(res.status(), path + ' ' + body.error).toBe(status)
    return body
  }
  const login = async (user: string) =>
    (await api('/v1/login', '', { user, password: 'local-demo-only' })).token
  const student = await login('learner'),
    other = await login('review_c')
  async function read() {
    const b = await api('/v2/bootstrap?campus=粤海')
    const context = {
      campus: '粤海',
      day: b.day,
      period: '午餐',
      catalog_version: b.catalog_version,
      media_version: b.media_version,
      config_version: b.config_version,
    }
    const items = (await api('/v1/catalog?' + new URLSearchParams(context))).items
    const dish = items.find((o: Offer) => o.name === '番茄滑蛋饭')
    expect(dish).toBeTruthy()
    return { dish, context }
  }
  const { dish, context } = await read()
  expect(dish.priceCents).toBe(1000)
  await api('/v2/me/meals', student, {
    requestId: randomUUID(),
    base: 0,
    data: { offer: dish.id, context: { ...context, revision: dish.revision } },
  })
  function propose(o: Offer, price: number, token = student) {
    const { id, name, campus, place, stall, spec, revision } = o
    return api('/v1/changes', token, {
      id: randomUUID(),
      operation: '价格变更',
      proof: '合成窗口价签',
      item: {
        id,
        name,
        campus,
        place,
        stall,
        spec,
        revision,
        price,
        checked: context.day,
        kind: '校内',
        period: '午餐',
        tags: [],
        knownFree: [],
      },
    })
  }
  const change = await propose(dish, 11)
  const path = '/v1/changes/' + change.id
  const decision = { ok: true, reason: '窗口价签已核实' }
  for (const token of [student, other]) await api(path + '/review', token, decision, 403)
  const requests: string[] = []
  p.on('request', (r) => requests.push(r.url()))
  await p.goto('http://127.0.0.1:5191')
  await p.getByLabel('维护账号').fill('review_a')
  await p.locator('input[type=password]').fill('local-demo-only')
  await button(p, '登录').click()
  await button(p, '审核').click({ timeout: 6500 })
  await expect(drawer(p)).toContainText('番茄滑蛋饭')
  await expect(drawer(p)).toContainText('¥10.00')
  await judge(p)
  await expect(p.locator('.version')).toContainText('目录 v' + (context.catalog_version + 1))
  const next = await read()
  expect(next.dish).toMatchObject({ id: dish.id, priceCents: 1100 })
  expect(next.context.catalog_version).toBe(context.catalog_version + 1)
  expect((await api('/v2/me/meals', student)).meals[0].priceCents).toBe(1000)
  expect(await api(path, student)).toMatchObject({ result: '已采纳', explanation: decision.reason })
  const rejected = await propose(next.dish, 12)
  await button(p, '刷新数据').click()
  await button(p, '审核').click()
  await judge(p, false)
  await expect(p.locator('.version')).toBeVisible()
  expect((await api('/v1/changes/' + rejected.id, student)).result).toBe('已驳回')
  expect((await read()).context.catalog_version).toBe(next.context.catalog_version)
  const author = await login('review_b')
  const own = await propose(next.dish, 13, author)
  await api('/v1/changes/' + own.id + '/review', author, decision, 403)
  // The second approval is HTTP 200 with a conflict result. It must not overwrite 14.
  const rival = await propose(next.dish, 14)
  const reviewer = await login('review_a')
  const rivalPath = '/v1/changes/' + rival.id + '/review'
  const accepted = await api(rivalPath, reviewer, decision)
  expect(await api(rivalPath, reviewer, decision)).toEqual(accepted)
  await api(rivalPath, reviewer, { ok: false, reason: '重复' }, 409)
  await button(p, '刷新数据').click()
  await button(p, '审核').click()
  await judge(p)
  await expect(p.getByText(/版本冲突，请刷新目录/)).toBeVisible()
  expect((await api('/v1/changes/' + own.id, author)).result).toBe('版本冲突')
  expect((await read()).dish.priceCents).toBe(1400)
  expect((await api('/v2/me/meals', student)).meals[0].priceCents).toBe(1000)
  expect(requests.some((url) => url.includes('/v2/me/'))).toBe(false)
  await open(p, '菜品管理')
  await p.getByPlaceholder('搜索菜品、食堂或窗口').fill('番茄滑蛋饭')
  await button(p, '提交变更').click()
  await p.getByLabel('报价（元）').fill('15')
  await reason(p).fill('另一张价签')
  await button(p, '提交申请').click()
  await confirm(p)
  await open(p, '工作台')
  await p.locator('tbody tr').first().getByText('详情').click()
  await expect(drawer(p)).toContainText('不能审核本人申请')
  await p.keyboard.press('Escape')
  await open(p, '图片管理')
  await button(p, '已绑定').click()
  await expect
    .poll(() =>
      p
        .locator('tbody img')
        .first()
        .evaluate((el: HTMLImageElement) => el.naturalWidth),
    )
    .toBeGreaterThan(0)
  expect(requests.some((url) => url.includes('/_lab/v2/media/'))).toBe(true)
  await open(p, '运营配置')
  await expect(p.getByLabel('推荐数量')).toBeDisabled()
  await button(p, '账号菜单').click()
  await button(p, '退出登录').click()
  await expect(p.getByLabel('维护账号')).toBeVisible()
  await p.getByLabel('维护账号').fill('review_c')
  await p.locator('input[type=password]').fill('local-demo-only')
  await button(p, '登录').click()
  await expect(p.getByLabel('校区')).toHaveValue('丽湖')
  await expect(p.locator('.queue')).toContainText('暂无符合条件的数据')
  await p.route('**/_lab/v2/admin/changes?**', (route) =>
    route.fulfill({ status: 401, json: { error: 'session_expired' } }),
  )
  await button(p, '刷新数据').click()
  await expect(p.getByLabel('维护账号')).toBeVisible()
  await expect(p.locator('tbody')).toHaveCount(0)
})
