package cn.campusbites

import androidx.activity.ComponentActivity
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.unit.dp
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], qualifiers = "zh-rCN-w411dp-h844dp-xxhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class StoreStateTest {
    @get:Rule val ui = createAndroidComposeRule<ComponentActivity>()
    private val id = "00000000-0000-4000-8000-000000000001"
    private val scope = MealScope("粤海", "2026-12-21", "午餐")

    private fun card() = obj("placeId" to id, "place" to "一食堂", "campus" to scope.campus,
        "total" to 7, "available" to 6, "matched" to 4, "kind" to "校内",
        "locationHint" to "03 号窗口等", "minPriceCents" to 1200, "maxPriceCents" to 1800,
        "ratingSummary" to obj("count" to 0), "unavailable" to 1, "soldOut" to 1, "pausedOffers" to 0)

    private fun launch(vararg cards: J):Bites {
        val b = Bites().apply {
            f = scope
            cfg = obj("catalog_version" to 1, "config_version" to 1, "media_version" to 1)
        }
        ui.setContent {
            MealTheme {
                DirectoryList(b) {
                    obj("campus" to scope.campus, "day" to scope.day, "period" to scope.period,
                        "version" to "v1", "total" to cards.size, "items" to cards.toList())
                }
            }
        }
        return b
    }

    private fun search(b:Bites) {
        ui.runOnIdle { b.discovery.term="九窗标准滑蛋" }
        ui.waitForIdle()
        // DirectoryPanel debounces typing before replacing the list.
        ui.mainClock.advanceTimeBy(400)
        org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper())
            .idleFor(400, java.util.concurrent.TimeUnit.MILLISECONDS)
        ui.waitForIdle()
    }

    @Test fun referenceMenuSeparatesShopTotalFromHitsAndHasNoMinimum() {
        val b=launch(card().put("matched",0).put("available",0).put("hitCount",3)
            .put("minPriceCents",J.NULL).put("maxPriceCents",J.NULL))
        search(b)
        ui.onNodeWithText("全店 参考菜单 · 共 7 道").assertIsDisplayed()
        ui.onNodeWithText("本次找到 3 道").assertIsDisplayed()
        ui.onNodeWithText("¥",substring=true).assertDoesNotExist()
    }

    @Test fun searchSeparatesAllShopMinimumFromQueryHitCount() {
        val b=launch(card().put("matchedMinPriceCents",1350).put("hitCount",1))
        search(b)
        ui.onNodeWithText("全店 4 道符合 · ¥13.50 起").assertIsDisplayed()
        ui.onNodeWithText("本次找到 1 道").assertIsDisplayed()
        ui.onNodeWithText("4 道符合 · ¥13.50 起").assertDoesNotExist()
        ui.runOnIdle { b.discovery.term="" }
        ui.waitForIdle()
        ui.onNodeWithText("本次找到 1 道").assertDoesNotExist()
        ui.onNodeWithText("4 道符合 · ¥13.50 起").assertIsDisplayed()
    }

    @Test fun branchReviewTapDoesNotEnterShopAndMatchedPriceUsesItsOwnScope() {
        val b=launch(card().put("matchedMinPriceCents",1350)
            .put("ratingSummary",obj("count" to 6,"average" to 4.3)))
        ui.onNodeWithText("4 道符合 · ¥13.50 起").assertIsDisplayed()
        ui.onNode(hasText("4.3 分 · 6 人") and hasClickAction())
            .assertHeightIsAtLeast(48.dp).performClick()
        ui.runOnIdle {
            org.junit.Assert.assertEquals(Route.PlaceReviews,b.route)
            org.junit.Assert.assertEquals(id,b.target.id)
            org.junit.Assert.assertFalse(b.discovery.shop.shop)
        }
    }

    private fun visible(text: String) =
        ui.onNodeWithText(text, substring = true, useUnmergedTree = true).assertIsDisplayed()

    @Test fun cardShowsLocationStoreRatingAndVerifiedCountWithoutLosingTheEntry() {
        launch(card())
        visible("粤海 · 03 号窗口等")
        visible("店铺 0 人评价")
        visible("暂无评分")
        visible("本餐已核实 6 道 · 符合条件 4 道")
        visible("¥12 – ¥18")
        ui.onNode(hasText("进店") and hasClickAction()).assertIsDisplayed().assertHeightIsAtLeast(48.dp)
    }

    @Test fun soldOutCardDoesNotClaimTheDishWasPaused() {
        launch(card())
        visible("售罄 1 道")
        ui.onNodeWithText("暂停供应", substring = true).assertDoesNotExist()
    }

    @Test fun distinctBranchCodesAndSeparateWindowStatesRemainVisible() {
        val first = card().put("locationHint", "东楼七层")
            .put("ratingSummary", obj("count" to 5, "average" to 4.0, "branchCode" to "AB12CD"))
            .put("total", 12).put("closed", 3).put("closedOffers", 1).put("pausedWindowOffers", 2)
            .put("expired", 1).put("pending", 1)
        val other = card().put("placeId", id.dropLast(1) + "2").put("locationHint", "东门 19 号窗口")
            .put("ratingSummary", obj("count" to 1, "branchCode" to "2233AA"))
        launch(first, other)
        visible("分店编号 AB12CD")
        visible("分店编号 2233AA")
        visible("4.0 分 · 5 人")
        visible("1 人 · 样本少")
        visible("粤海 · 东楼七层")
        visible("粤海 · 东门 19 号窗口")
        visible("窗口停业 1 道")
        visible("窗口暂停 2 道")
        visible("已过期 1 道")
        visible("待核实 1 道")
    }

    @Test fun aggregateOnlyOrContradictoryCountsDoNotInventReasons() {
        val old = card().put("closed", 1).put("total", 8).put("soldOut", 3)
        old.remove("locationHint")
        launch(old)
        visible("窗口暂停或停业 1 道")
        visible("暂不可选 1 道")
        ui.onNodeWithText("售罄", substring = true).assertDoesNotExist()
    }

    @Test fun reopenedButNotReverifiedShowsPendingWithoutAPriceOrInventedScore() {
        launch(card().apply {
            put("available", 0)
            put("matched", 0)
            put("pending", 7)
            put("soldOut", 0)
            put("unavailable", 0)
            remove("ratingSummary")
            remove("minPriceCents")
            remove("maxPriceCents")
        })
        visible("参考菜单 · 共 7 道")
        visible("待核实 7 道")
        visible("店铺评分暂不可用")
        ui.onNodeWithText("¥", substring = true).assertDoesNotExist()
        ui.onNodeWithText("本餐已核实", substring = true).assertDoesNotExist()
    }
}
