/* Run only the checked-in prototype. Synthetic DOM tests neither layout nor Android. */
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const vm = require('node:vm')
const assert = require('node:assert/strict')
const source = readFileSync(join(__dirname, '../docs/050/design.html'), 'utf8')
const script = source.match(/<script>([\s\S]*?)<\/script>/)[1]
const results = []
function check(id, expected, test) {
  const screen = {}, nav = {}, notes = {}
  const state = vm.createContext({ document: { getElementById: k => ({screen, nav, notes})[k] } })
  const run = js => vm.runInContext(js, state, {timeout: 2000})
  run(script)
  const text = html => html.replace(/<[^>]*>/g,'').trim()
  const trace = []
  function hit(label, index = 0) {
    const buttons = (screen.innerHTML + nav.innerHTML + source.match(/<aside>([\s\S]*?)<\/aside>/)[1])
      .matchAll(/<button[^>]*onclick="([^"]+)"[^>]*>([\s\S]*?)<\/button>/g)
    const btn = Array.from(buttons).filter(m => text(m[2]) === label)[index]
    assert.ok(btn, id + ' cannot activate ' + label + ': ' + text(screen.innerHTML))
    trace.push(label)
    run(btn[1])
  }
  const see = value => assert.ok(text(screen.innerHTML).includes(value), id + ' expected ' + value + ': ' + text(screen.innerHTML))
  const absent = value => assert.ok(!text(screen.innerHTML).includes(value), id + ' unexpected ' + value)
  const same = (expr, value) => assert.equal(run(expr),value,id + ' ' + expr)
  test(hit, see, absent, same, screen)
  results.push({id, expected, steps: trace, actual:text(screen.innerHTML), destinations:text(nav.innerHTML)})
}

check('entry','欢迎页无导航，三入口均可达，返回后无残留',(hit,see,absent,same)=>{
  same('nav.innerHTML',''); see('游客访问'); absent('今天吃什么')
  hit('登录'); see('登录食间'); hit('‹ 返回')
  hit('注册'); see('注册食间'); hit('‹ 返回')
  hit('游客访问'); same('role','guest'); same('labels.length',4); see('今天吃什么')
})
check('direct','登录到选餐，退出清会话，注册进入选餐',(hit,see,absent,same)=>{
  hit('登录'); hit('模拟登录'); hit('我的'); see('学生'); absent('审核')
  hit('退出账号'); same('role','none'); same('nav.innerHTML','')
  hit('注册'); hit('模拟注册并登录'); see('今天吃什么'); same('role','member')
})
check('cancel','发现取消保留滚动、预算、视图和原选项，零写入',(hit,see,absent,same,screen)=>{
  hit('游客访问'); hit('¥15 以内'); hit('发现'); hit('图文')
  screen.scrollTop = 137
  hit('收藏',1); see('登录后继续「收藏」'); same('nav.innerHTML','')
  hit('没有账号，去注册'); hit('‹ 返回'); see('发现'); see('列表')
  assert.equal(screen.scrollTop,137); same('budget',12); same('fav.length',0)
})
check('favorite','注册后再确认原菜，返回发现，退出清除展示',(hit,see,absent,same)=>{
  hit('游客访问'); hit('发现'); hit('收藏',1); hit('没有账号，去注册'); hit('模拟注册并登录')
  see('香菇滑鸡饭'); same('fav.length',0); hit('确认收藏'); same('fav[0]',1); see('发现')
  hit('我的'); see('香菇滑鸡饭'); hit('退出账号'); hit('游客访问'); absent('已收藏')
})
check('changed','登录后和确认前均复核下架，阻止旧写入',(hit,see,absent,same)=>{
  hit('游客访问'); hit('发现'); hit('收藏'); hit('模拟目标下架'); hit('模拟登录')
  see('已下架'); absent('番茄滑蛋饭'); same('fav.length',0)
  hit('收藏'); hit('模拟目标下架'); hit('确认收藏'); see('已下架'); same('fav.length',0)
})
for(const dest of ['记录','我的']) {
  check('read'+dest,'游客拦截后直接打开'+dest+'，无确认写入',(hit,see,absent,same)=>{
    hit('游客访问'); hit(dest); see('登录后继续「'+dest+'」'); absent('学生'); absent('本周')
    hit('模拟登录'); same('view',dest==='记录'?2:3); same('pending','')
  })
}
check('details','图文详情、来源与同版比较可公开访问，原菜可取消收藏',(hit,see,absent,same)=>{
  hit('游客访问'); hit('发现'); hit('图文'); see('示意'); see('暂无图片')
  hit('详情'); see('03 号窗口'); see('来源'); see('核实'); hit('比较'); see('香菇滑鸡饭'); see('番茄滑蛋饭')
  hit('‹ 返回'); hit('收藏'); hit('模拟登录'); hit('返回，不更改'); see('详情'); same('fav.length',0)
})
check('skip','售罄保留限制，降预算无解，撤销恢复原菜',(hit,see,absent,same)=>{
  hit('游客访问'); hit('卖完了，换一道'); see('同窗口替换'); see('香菇滑鸡饭'); hit('¥15 以内')
  see('没有符合'); see('避花生'); see('调至 14 元'); same('budget',12)
  hit('撤销'); see('番茄滑蛋饭'); absent('没有符合'); same('budget',12)
})
check('budget','用户明确调整预算才展示新增候选，跳过全部不劝涨价',(hit,see,absent,same)=>{
  hit('游客访问'); hit('卖完了，换一道'); hit('¥15 以内'); hit('调至 14 元可选香菇滑鸡饭')
  same('budget',14); hit('卖完了，换一道'); see('没有符合'); absent('调至')
})
check('record','选定与登录不计餐，确认后可回查删除重算',(hit,see,absent,same)=>{
  hit('游客访问'); hit('就吃这个'); same('meals.length',0); hit('确认吃过'); hit('模拟登录')
  same('meals.length',0); hit('确认已吃过'); hit('记录'); see('本周 1 餐')
  hit('查看报表'); see('吃过 1'); see('明确喜欢 0'); absent('下单')
  hit('回查原记录'); hit('删除'); hit('确认删除'); see('本周 0 餐'); same('meals.length',0)
})
check('offline','断网清除候选并重试，临时限制保持',(hit,see,absent,same)=>{
  hit('游客访问'); hit('¥15 以内'); hit('服务不可用'); see('连不上'); absent('番茄'); absent('调至')
  hit('重试'); see('本餐首选'); same('budget',12)
})
check('empty','未核实仅引导在线参考，加载与登录过期单独展示',(hit,see,absent,same)=>{
  hit('加载中'); see('正在'); absent('本餐首选')
  hit('尚未核实'); see('还没核实'); absent('调至'); hit('看参考菜单'); see('参考价'); hit('收藏')
  hit('模拟登录'); hit('确认收藏'); hit('我的'); see('番茄滑蛋饭')
  hit('登录过期'); see('登录已过期'); absent('番茄'); same('nav.innerHTML',''); hit('‹ 返回'); see('游客访问')
})
process.stdout.write(JSON.stringify(results,null,2))
