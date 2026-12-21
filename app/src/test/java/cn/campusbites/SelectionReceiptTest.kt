package cn.campusbites

import android.os.Looper
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.shadow.api.Shadow

/** Return a newer menu only after the history write or its matching receipt.
 * The real write, snapshot loader, response validation and UI state stay in the test. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], shadows = [SelectionReceiptTest.Replies::class],
    instrumentedPackages = ["cn.campusbites"])
class SelectionReceiptTest {
    @Implements(value = CloudApi::class, isInAndroidSdk = false)
    class Replies {
        lateinit var reply: (String, J?) -> J

        @Implementation
        fun call(path: String, body: J?, token: String?, method: String): J = reply(path, body)
    }

    private val f = MealScope("甲", "2026-12-21", "午餐")
    private val id = "00000000-0000-4000-8000-000000000001"
    private val request = "00000000-0000-4000-8000-000000000002"
    private val calls = CopyOnWriteArrayList<String>()

    private fun row(n: Int = 1, cents: Int = 900, revision: Int = 1) = obj(
        "id" to id.dropLast(1) + n, "name" to "试验菜", "status" to "供应", "campus" to f.campus,
        "place" to "甲餐厅", "kind" to "校内", "source" to "合成", "priceCents" to cents,
        "checked" to f.day, "period" to f.period, "verifiedAt" to 100, "expiresAt" to 900,
        "revision" to revision, "spec" to "单份", "media" to J.NULL
    )

    private fun snapshot(version: Int) = obj(
        "campus" to f.campus, "day" to f.day, "period" to f.period, "server_time" to 200,
        "catalog_version" to version, "media_version" to version, "config_version" to 1,
        "schema_version" to 2, "minimumClient" to 1, "budgets" to listOf(15), "defaultBudget" to 15,
        "periods" to listOf(f.period), "campuses" to listOf(f.campus)
    )

    private fun user(version: Int) = snapshot(version).apply {
        put("user", "synthetic")
        put("uid", "student")
        put("revision", version)
        put("role", "student")
        put("profile", J())
        for (key in listOf("favorites", "blocked", "history", "meals", "scopes")) put(key, A())
    }

    private fun runWrite(
        newItem: J, offPage: Boolean = false, replay: Boolean = false,
        receiptHead: Int = 2, loadedHead: Int = receiptHead, previousPeriod: String = f.period
    ): Bites {
        val state = Bites()
        val hash = "a".repeat(64)
        val original = obj("offerId" to id, "url" to "/v2/media/$id/1/$hash", "sha256" to hash,
            "status" to "approved", "author" to "合成", "license" to "CC0", "kind" to "同款参考",
            "source" to "https://commons.wikimedia.org/wiki/File:Fixture.jpg",
            "terms" to "https://creativecommons.org/publicdomain/zero/1.0/deed.en",
            "width" to 1440, "height" to 1080, "revision" to 1)
        val old = row().put("period", previousPeriod).put("media", original)
        assertNotNull(old.authorizedPhoto(200))
        state.accept(Snapshot(snapshot(1), f, user(1), obj("items" to listOf(old)), emptyList()))
        Bites::class.java.getDeclaredField("session").apply { isAccessible = true }.set(state, "synthetic")
        val write = Write("history", obj("requestId" to request, "base" to 1,
            "data" to obj("chosen" to id, "ids" to listOf(id), "day" to f.day,
                "period" to previousPeriod, "context" to f.copy(period = previousPeriod).context(state.cfg, old))),
            "", Route.Home, selection = old)
        if (replay) state.uncertain = write
        val origin = if (replay) "/v2/me/requests/$request" else "/v2/me/history"
        val transport = Shadow.extract<Replies>(CloudApi)
        transport.reply = { path, body ->
            calls.add(path)
            when (path.substringBefore('?')) {
                origin -> obj("requestId" to request, "revision" to 2,
                    "currentRevision" to receiptHead, "resource" to "history")
                "/v2/me" -> user(2).put("revision", loadedHead).apply {
                    if (loadedHead == 2) put("history", A(listOf(obj("chosen" to id))))
                }
                "/v2/bootstrap" -> snapshot(2)
                "/v2/selection" -> {
                    val confirm = body?.s("action") == "confirm"
                    if (confirm) {
                        calls.add("confirm:" + body?.s("offer"))
                        if (newItem.s("status") != "供应") throw CloudError(409, "no_longer_eligible")
                    }
                    val rows = if (offPage && !confirm) listOf(row(3), row(4), row(5)) else listOf(newItem)
                    snapshot(2).put("items", A(rows)).put("state", "ok").put("effective", obj("budget" to 15))
                }
                "/v1/menus" -> snapshot(2).put("total", 1).put("version", "v2").put("offset", 0)
                    .put("items", A(listOf(newItem)))
                else -> throw AssertionError("unexpected route " + path)
            }
        }
        state.write(write)
        var attempts = 1000
        while (state.busy && --attempts > 0) {
            shadowOf(Looper.getMainLooper()).idle()
            Thread.sleep(5)
        }
        assertFalse(state.busy)
        assertEquals(origin, calls.first())
        assertEquals(if (replay) 0 else 1, calls.count { it == "/v2/me/history" })
        assertEquals(state.error, 2, state.cfg.i("media_version"))
        assertNull(state.uncertain)
        return state
    }

    @Test fun revokedPhotoCannotReturnAfterSelectionConfirmation() {
        val state = runWrite(row())
        assertEquals(id, state.chosen?.id())
        assertTrue(requireNotNull(state.chosen).isNull("media"))
        assertSame(state.rank.rows().single(), state.chosen)
    }

    @Test fun changedPriceReleasesChoiceWithoutUndoingHistory() {
        val state = runWrite(row(cents = 1100, revision = 2))
        assertNull(state.chosen)
        assertTrue(state.error.contains("¥9 → ¥11"))
        assertEquals(id, state.me.rows("history").single().s("chosen"))
    }

    @Test fun soldOutNoLongerRankedIsNotResurrected() {
        val state = runWrite(row().put("status", "售罄"), offPage = true)
        assertNull(state.chosen)
        assertTrue(state.error.contains("售罄"))
    }

    @Test fun replayOfOlderReceiptChecksOffPageChoiceWithoutWritingAgain() {
        val state = runWrite(row(), offPage = true, replay = true)
        assertEquals(listOf("confirm:$id"), calls.filter { it.startsWith("confirm:") })
        assertEquals(id, state.chosen?.id())
        assertTrue(requireNotNull(state.chosen).isNull("media"))
    }

    @Test fun supersededReceiptDoesNotReinstateTheOldChoice() {
        val state = runWrite(row(), replay = true, receiptHead = 3)
        assertNull(state.chosen)
        assertTrue(state.error.isNotBlank())
    }

    @Test fun historyRemovedBetweenReceiptAndReloadDoesNotReinstateChoice() {
        val state = runWrite(row(), replay = true, loadedHead = 3)
        assertNull(state.chosen)
        assertTrue(state.error.isNotBlank())
    }

    @Test fun replayOfAnotherPeriodDoesNotChooseTheSameDishForLunch() {
        val state = runWrite(row(), replay = true, previousPeriod = "早餐")
        assertNull(state.chosen)
        assertTrue(state.error.isNotBlank())
    }

    @Test fun offPageNewSelectionRequiresIndependentConfirmation() {
        val state = runWrite(row(), offPage = true)
        assertEquals(listOf("confirm:$id"), calls.filter { it.startsWith("confirm:") })
        assertEquals(id, state.chosen?.id())
        assertTrue(requireNotNull(state.chosen).isNull("media"))
    }
}
