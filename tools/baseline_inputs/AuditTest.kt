package cn.campusbites

import android.graphics.Bitmap
import android.graphics.Canvas
import java.io.File
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "zh-rCN-w390dp-h844dp-xhdpi")
@org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
class AuditTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()
    private lateinit var state: AppState

    @Before fun prepare() {
        state = ui.runOnIdle { ViewModelProvider(ui.activity)[AppState::class.java] }
        ui.waitUntil(20_000) { !state.loading }
        ui.runOnIdle { state.clearPrivate() }
    }

    private fun click(vararg labels: String) {
        for (label in labels) {
            ui.onNodeWithText(label).performClick()
            ui.waitForIdle()
        }
    }

    private fun closeDetail() {
        ui.onNodeWithContentDescription("关闭").performClick()
        ui.waitForIdle()
    }

    private fun shot(name:String) {
        ui.waitForIdle()
        ui.runOnIdle {
            val v=ui.activity.window.decorView
            val b=Bitmap.createBitmap(v.width,v.height,Bitmap.Config.ARGB_8888)
            v.draw(Canvas(b))
            val output=File("build/previews/$name.png")
            output.parentFile?.mkdirs()
            output.outputStream().use{b.compress(Bitmap.CompressFormat.PNG,100,it)}
        }
    }
    @Test fun batchThenSoldOut() {
        click("换一批")
        check(state.ranking.top.first().item.id=="02")
        click("卖完了，换一道")
        shot("different")
        println("Replacement="+state.ranking.top.map{it.item.name+":"+it.item.stall})
        assertEquals("01",state.ranking.top.first().item.id)
    }
    @Test fun editingLikesShouldKeepExplicitMealConstraints() {
        click("15元以内","12元","口味","只看清淡","花生","应用本餐条件")
        check(state.filters.budget==12 && state.filters.exclude.contains("花生"))
        shot("before")
        click("我的","编辑","家常","保存档案","选餐")
        shot("after")
        println("Filters="+state.filters+" dishes="+state.ranking.top.map{it.item.name})
        assertTrue(state.filters.budget==12 && "花生" in state.filters.exclude && state.filters.light)
    }
    @Test fun noVerifiedMealsOnFirstInstall() {
        click("示例菜单","全部核实菜单")
        ui.onNodeWithText("没有符合条件的菜").assertIsDisplayed()
        shot("zero")
        println("real="+state.ranking.results.size+" filtered="+state.ranking.failures)
        assertEquals(0,state.ranking.results.size)
    }
    @Test fun demoMealCounts() {
        click("就吃这个","确认吃过","太油","以后少油","预览就餐记录","确认保存","记录")
        shot("example")
        println("demo="+state.me.meals.map{it.source}+" profile.lessOil="+state.me.lessOil)
        ui.onNodeWithText("本周 1 餐").assertIsDisplayed()
        assertTrue(state.me.lessOil)
    }
    @Test fun noSpiceLabel() {
        click("我的","编辑","不辣","保存档案","选餐")
        println("spice="+state.me.profile.spice+" results="+state.ranking.top.map{it.item.name+it.item.tags})
        assertFalse(state.ranking.top.any{"香辣" in it.item.tags})
    }
    @Test fun noSpiceAt12() {
        click("我的","编辑","不辣","保存档案","选餐","15元以内","12元")
        println("softSpice="+state.me.profile.spice+" budget=12 results="+state.ranking.top.map{it.item.name+it.item.tags})
        assertTrue(state.ranking.top.any{"香辣" in it.item.tags})
    }
    @Test fun publicCatalogSnapshot() {
        val remote=RemoteMenu(ui.activity.cacheDir) { path ->
            val offset=path.substringAfter("offset=")
            java.io.File("src/test/resources/page"+offset+".json").readText()
        }
        val rows=remote.refresh().items
        check(remote.cached()!!.items==rows)
        check(rows.map{it.id}.toSet()==state.menu.filter{!it.demo}.map{it.id}.toSet())
        val campus=rows.filter{it.kind=="校内"}
        val specific=campus.filter{it.price!=null && it.specificWindow}
        println("snapshot="+rows.size+" pricedCampus="+campus.count{it.price!=null}+" unambiguousWindowAndPrice="+specific.size)
        println("groups="+specific.groupBy{it.window}.mapValues{it.value.size})
        val total=listOf("粤海","丽湖").sumOf{ c->periods.sumOf{p->
            rank(rows,Filters(campus=c,demo=false,period=p,budget=500),Personal(),state.day).results.size
        }}
        println("verifiedAcrossBothCampusesAllPeriods="+total)
        assertEquals(0,total)
    }
    @Test fun forecastMatchesWhenTemporaryReleased() {
        click("15元以内","12元","口味","只看清淡","花生","应用本餐条件","就吃这个","确认吃过","太油","以后少油","预览就餐记录")
        ui.onNodeWithText("按当前目录预计首选 香菇滑鸡饭",substring=true).assertExists()
        click("仅本餐避开")
        ui.onNodeWithText("按当前目录预计首选 菌菇汤面",substring=true).assertExists()
        click("确认保存")
        assertEquals("菌菇汤面",state.ranking.top.first().item.name)
    }
    @Test fun initialGuestBypassIsPresent() {
        check(state.currentUser==null)
        shot("launch04")
        click("番茄滑蛋饭","收藏")
        check(state.me.favorites.contains("01"))
        val store=ui.activity.getSharedPreferences("capsule-v2",0)
        check(store.contains("me:@guest"))
        println("guest launch straight to home, favorite stored in capsule-v2")
    }
    @Test fun profileUndoKeepsTemporary() {
        click("15元以内","12元","口味","只看清淡","花生","应用本餐条件","我的","编辑","家常","保存档案","撤销","选餐")
        println("profile undo="+state.filters)
        shot("undo04")
        assertTrue(state.filters.budget==12 && "花生" in state.filters.exclude && state.filters.light)
    }
    @Test fun changingDefaultBudget() {
        click("我的","编辑")
        ui.onNode(hasSetTextAction()).performTextReplacement("18")
        click("保存档案","选餐")
        println("budget saved="+state.me.profile.budget+" applied="+state.filters.budget)
        assertEquals(18,state.me.profile.budget)
        assertEquals(18,state.filters.budget)
    }
    @Test fun cloudCatalogAndTwoSessions() = kotlinx.coroutines.runBlocking {
        require(BuildConfig.SYNC_BASE.startsWith("http://127.0.0.1:"))
        val who="test"+System.nanoTime().toString().takeLast(10)
        val a=SyncClient.authenticate(who,"fixtureonly",true)
        val b=SyncClient.authenticate(who,"fixtureonly",false)
        val reviewer=SyncClient.authenticate("reviewer","fixtureonly",false)
        val key=ServingKey("粤海",campusDay().toString(),"午餐")
        val menu=fetchServing(key)
        val o=menu.items.first { it.stall=="小炒窗口" && it.place=="凯风餐厅" }
        suspend fun revise(d:Offer, price:Double, op:String):Serving {
            val change=Change(d.copy(checked=key.day,period=key.period,status="供应",price=price,tags=setOf("清淡"),knownFree=setOf("花生")),op,"synthetic",who)
            val prior=fetchServing(key).version
            val pending=CampusReview.propose(a,change)
            check(pending.result=="待审核" && fetchServing(key).version==prior)
            val done=CampusReview.review(reviewer,pending,true,"fixture")
            check(done.result=="已采纳")
            return fetchServing(key)
        }
        val first=revise(o,12.0,"核实供应")
        val item=first.items.single{it.id==o.id}
        val f=Filters(campus=key.campus,demo=false,light=true,exclude=setOf("花生"))
        check(rank(first.items,f,Personal(),campusDay()).top.single().item.id==o.id)
        val after=revise(item,13.0,"价格变更")
        check(after.items.single{it.id==o.id}.price==13.0)
        val me=Personal(favorites=setOf(o.id),meals=listOf(Meal(offer=o.id,name=o.name,period="午餐",day=campusDay().minusDays(1).toString())))
        check(rank(after.items,f.copy(yesterday=true),me,campusDay()).top.isEmpty())
        check(rank(after.items,f,Personal(blocked=setOf(o.id)),campusDay()).top.isEmpty())
        check(rank(after.items,f.copy(budget=12),Personal(),campusDay()).top.isEmpty())
        val json=codec.encodeToString(Personal.serializer(),me)
        check(SyncClient.upload(a,0,json)==1L)
        check(SyncClient.upload(a,0,json)==1L)
        check(parsePersonal(SyncClient.download(b).json!!).favorites.contains(o.id))
        val conflict=runCatching{SyncClient.upload(b,0,null)}.exceptionOrNull()
        check(conflict is SyncError && conflict.revision==1L)
        check(SyncClient.upload(b,1,null)==2L)
        check(SyncClient.download(a).json==null)
        println("HTTP: versions="+listOf(menu.version,first.version,after.version)+" stable ID, budget, yesterday, block, two sessions, conflict and deletion OK")
        SyncClient.logout(a); SyncClient.logout(b); SyncClient.logout(reviewer)
        Unit
    }
}
