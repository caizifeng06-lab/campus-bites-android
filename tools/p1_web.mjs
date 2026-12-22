// Run against an unmodified, disposable copy of console/ with its dependencies installed.
import {createRequire} from 'node:module'
import {resolve,join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {readFileSync} from 'node:fs'
import assert from 'node:assert/strict'
const root=resolve(process.argv[2])
const out=resolve(process.argv[3])
const fromConsole=createRequire(join(root,'package.json'))
const {chromium}=fromConsole('@playwright/test')
const {createServer}=await import(pathToFileURL(fromConsole.resolve('vite')))
const server=await createServer({root,mode:'lab',logLevel:'error',server:{host:'127.0.0.1',port:5191,strictPort:true}})
await server.listen()
let browser
try{
  browser=await chromium.launch({channel:'msedge',headless:true})
  const p=await browser.newPage({viewport:{width:1440,height:980}})
  await p.route('**/*',r=>new URL(r.request().url()).origin==='http://127.0.0.1:5191'?r.continue():r.abort())
  const shot=name=>p.screenshot({path:join(out,'web-'+name+'.png')})
  const click=name=>p.getByRole('button',{name,exact:true}).first().click({timeout:12000})
  const drawer=p.locator('.el-drawer:visible')
  const actions=[]
  p.on('response',r=>{
    if(r.url().includes('/_lab/'))actions.push([r.request().method(),r.status(),new URL(r.url()).pathname.endsWith('/review')])
  })
  try{
    await p.goto('http://127.0.0.1:5191')
    await p.getByLabel('维护账号').fill('reviewer')
    await p.locator('input[type=password]').fill(readFileSync(0,'utf8').trim())
    await click('登录')
    await click('审核')
    const text=await drawer.innerText()
    assert(text.includes('番茄滑蛋饭') && text.includes('¥10.00') && text.includes('¥11.00'))
    await p.getByPlaceholder('填写可核对的事实，不含个人信息').fill('窗口价签已核实')
    await shot('diff')
    await click('审核通过')
    await click('确认操作')
    await drawer.waitFor({state:'hidden',timeout:12000})
    await p.locator('.version').filter({hasText:'目录 v'+process.argv[4]}).first().waitFor({timeout:10000})
    assert.equal(actions.filter(([method,status,review])=>review && status===200 && method==='POST').length,1)
    await shot('updated')
  }catch(e){
    await shot('failure')
    throw e
  }
}finally{
  if(browser)await browser.close()
  await server.close()
}
