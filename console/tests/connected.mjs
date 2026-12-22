// Offline browser proof for the actual built files, an ephemeral service and a fresh database.
import { chromium, expect } from '@playwright/test'
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import assert from 'node:assert/strict'
const {url, accounts, output} = JSON.parse(readFileSync(0,'utf8'))
assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/)
const browser = await chromium.launch({channel:process.env.PW_CHANNEL || undefined})
const page = await browser.newPage({viewport:{width:1440,height:960},locale:'zh-CN',serviceWorkers:'block'})
const failures = [], seen = new Set(), visited = new Set()
const shot = name => page.screenshot({path:join(output,name+'.png'),animations:'disabled'})
const btn = name => page.getByRole('button',{name,exact:true}).first()
const capture = async name => {
  await page.waitForLoadState('networkidle')
  await expect(btn('重新读取')).toHaveCount(0)
  await expect(page.locator('body')).not.toContainText(/模拟身份|手机端模拟|本地联调|切换身份/)
  await shot(name)
}
page.setDefaultTimeout(9500)
page.on('pageerror',()=>failures.push('script'))
page.on('response',r=>{
  const path = new URL(r.url()).pathname
  if (r.status() >= 400) failures.push('http-'+r.status())
  if (path.startsWith('/console-api/')) seen.add(path.slice(12).replace(/\/[a-f0-9-]{36,}/gi,'/:id'))
})
await page.route('**/*',route=>{
  const u=route.request().url()
  if (!u.startsWith(url) || u.includes('/_lab/') || u.includes('/demo/')){
    failures.push('foreign or demo route')
    return route.abort()
  }
  return route.continue()
})
async function login(name) {
  const input=page.getByLabel('维护账号')
  await expect(input).toBeVisible()
  await input.fill(name)
  await page.locator('input[type=password]').fill(accounts[name])
  await btn('登录').click()
  await expect(page.locator('.version')).toBeVisible({timeout:18000})
  await expect(page.locator('nav').getByTitle('用户权限')).toHaveCount(name==='operator_a'?1:0)
}
async function logout(){
  await btn('账号菜单').click()
  await Promise.all([page.waitForResponse(r=>r.url()===url+'console-api/v1/logout' && r.ok()),btn('退出登录').click()])
  await expect(page.getByLabel('维护账号')).toBeVisible()
  assert.equal(await page.evaluate(()=>localStorage.length + sessionStorage.length),0)
}
async function open(title,file,api,selector){
  const check=api ? page.waitForResponse(r=>new URL(r.url()).pathname==='/console-api'+api && r.ok()) : Promise.resolve()
  await Promise.all([check,page.locator('nav').getByTitle(title).click()])
  await expect(page.locator('h1')).toHaveText(title)
  if (selector) await expect(page.locator(selector).first()).toBeVisible()
  await capture(file)
  visited.add(title)
  console.log('OK',title)
}
try {
  const response=await page.goto(url)
  assert.match(response.headers()['content-security-policy'],/connect-src 'self';/)
  await expect(page.getByLabel('维护账号')).toBeVisible()
  await shot('00-login')
  await login('review_a')
  const row=page.locator('tbody tr').filter({hasText:'宫保鸡丁'}).first()
  await expect(row).toContainText('13.50')
  await capture('01-home')
  visited.add('工作台')
  await row.getByText('审核',{exact:true}).click()
  const drawer=page.locator('.el-drawer:visible')
  await expect(drawer).toContainText('12.00')
  await expect(drawer).toContainText('13.50')
  await drawer.getByPlaceholder('填写可核对的事实，不含个人信息').fill('午餐价格已核对')
  await shot('02-compare')
  await btn('审核通过').click()
  await btn('确认操作').click()
  await expect(drawer).toHaveCount(0)
  await expect(row).toHaveCount(0)
  await open('窗口热度','03-heat','/v2/admin/summary','tbody')
  await open('食堂与窗口','04-places',null,'tbody')
  await open('目录层级','05-venues','/v2/admin/venues','tbody')
  await open('菜品管理','06-dishes',null,'tbody')
  await expect.poll(()=>page.locator('tbody img').evaluateAll(xs=>xs.filter(x=>x.naturalWidth && x.getAttribute('src')?.startsWith('/console-api/v2/media/')).length)).toBeGreaterThan(0)
  await open('当餐供应','07-supply',null,'tbody')
  await open('周边商家','08-nearby','/v1/menus','tbody')
  await open('纠错审核','09-review')
  await open('图片管理','10-media')
  await btn('待审核').click()
  await capture('10-pending')
  await open('评价审核','11-reviews','/v2/reviews/queue')
  await btn('举报记录').click()
  await capture('11-reported')
  await open('运营配置','12-config','/v2/admin/config')
  await expect(btn('修改配置')).toBeVisible()
  const usage = page.getByRole('region',{name:'选餐助手用量'})
  await expect(usage).toHaveCount(0)
  await open('操作日志','13-log','/v2/admin/audit','tbody')
  await logout()
  await login('operator_a')
  await open('运营配置','12-operator','/v2/admin/config')
  await expect(usage).toContainText('已关闭')
  await Promise.all([
    page.waitForResponse(r=>new URL(r.url()).pathname==='/console-api/v2/admin/config' && r.ok()),
    btn('刷新用量').click()
  ])
  await expect(usage).toContainText('本控制台服务进程')
  assert(![...seen].some(path=>path.startsWith('/v2/ai/')))
  await open('用户权限','14-permissions','/v2/admin/users','tbody')
  await logout()
  assert.equal(visited.size,13)
  for (const path of ['/v1/login','/v1/logout','/v1/catalog','/v2/admin/session','/v2/bootstrap','/v2/admin/review-reports','/v2/admin/media','/v2/admin/changes']){
    assert(seen.has(path),path)
  }
  assert.deepEqual(failures,[])
  // No account names, inputs, bearer headers, query strings or screenshots in JSON.
  writeFileSync(join(output,'browser.json'),JSON.stringify({pages:[...visited],requests:[...seen].filter(x=>!x.includes('/v2/media/')),faults:failures},null,2))
} catch(e) {
  if (await page.locator('input[type=password]').count()===0) await shot('failed')
  throw e
} finally {
  await browser.close()
}
