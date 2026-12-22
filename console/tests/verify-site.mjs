// Read-only check for the named site. Never takes a credential, never submits a form.
import { chromium } from '@playwright/test'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
const origin = 'https://campus-admin.qianban.cloud'
const hash = bytes => createHash('sha256').update(bytes).digest('hex')
const browser = await chromium.launch({ channel: process.env.PW_CHANNEL || undefined })
try {
  const p = await browser.newPage({ serviceWorkers: 'block' })
  await p.route('**/*', route => {
    const r=route.request()
    return r.method()==='GET' && new URL(r.url()).origin===origin ? route.continue() : route.abort()
  })
  const home = await p.goto(origin+'/',{waitUntil:'networkidle',timeout:20000})
  const csp = (await home.headersArray()).filter(h=>h.name.toLowerCase()==='content-security-policy')
  const connectSelf = csp.length>0 && csp.every(h=>
    h.value.split(',').every(v=>/(?:^|;)\s*connect-src\s+'self'\s*(?:;|$)/i.test(v)))
  const get = async path=>{
    const r=await p.request.get(origin+'/console-api'+path,{maxRedirects:0,timeout:12000})
    const json = /^application\/json\b/i.test(r.headers()['content-type']||'') ? await r.json().catch(()=>null) : null
    return {status:r.status(), json}
  }
  const session=await get('/v2/admin/session')
  const boot=await get('/v2/bootstrap?campus='+encodeURIComponent('粤海'))
  const index=hash(await home.body())
  const ready=home.status()===200 && connectSelf && session.status===401 &&
    !!session.json?.error && boot.status===200 && boot.json?.schema_version===2
  const live=process.argv.includes('--live')
  const build=live?'dist-live':'dist-connected'
  const online=ready && index===hash(readFileSync(new URL('../'+build+'/index.html',import.meta.url))) &&
    (!live || await p.getByText('正式环境 · 仅限授权维护者',{exact:true}).isVisible()) &&
    await p.getByLabel('维护账号').isVisible() && await p.locator('input[type=password]').isVisible()
  console.log(JSON.stringify({index,connectSelf,session:session.status,bootstrap:boot.status,ready,online}))
  if (!(process.argv.includes('--ready') ? ready : online)) process.exitCode=1
} finally {
  await browser.close()
}
