package cn.campusbites

import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.put
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.net.SocketTimeoutException
import java.net.URLDecoder
import java.time.LocalDate

class RemoteMenuTest {
    @get:Rule val directory = TemporaryFolder()
    private val catalog by lazy {
        decodeMenu(File("src/main/assets/szu.json").readText(), "校内") +
            decodeMenu(File("src/main/assets/nearby.json").readText(), "周边")
    }

    private fun page(
        items: List<Offer>, total: Int = items.size, offset: Int = 0, version: String = "baseline"
    ) = buildJsonObject {
        put("version", version)
        put("offset", offset)
        put("limit", 100)
        put("total", total)
        put("items", codec.encodeToJsonElement(items))
    }.toString()

    @Test fun allSixPagesSurviveRestartAndStayUnconfirmed() {
        val offsets = mutableListOf<Int>()
        val menus = RemoteMenu(directory.root) { path ->
            assertTrue(path.matches(Regex("menus[?]limit=100&offset=[0-9]+")))
            val offset = path.substringAfter("offset=").toInt()
            offsets.add(offset)
            page(catalog.drop(offset).take(100), catalog.size, offset)
        }
        assertNull(menus.cached())
        val snapshot = menus.refresh()
        assertEquals(listOf(0, 100, 200, 300, 400, 500), offsets)
        assertEquals(545, snapshot.items.map { it.id }.toSet().size)
        assertEquals(325, snapshot.items.count { it.kind == "校内" })
        assertEquals(220, snapshot.items.count { it.kind == "周边" })
        assertTrue(snapshot.items.any { it.price == null })
        assertTrue(snapshot.items.none { it.demo })
        assertTrue(rank(snapshot.items, Filters(demo = false), Personal(), LocalDate.now()).results.isEmpty())
        assertEquals(snapshot, RemoteMenu(directory.root).cached())
    }

    @Test fun filteredAndEmptyQueriesNeverReplaceCompleteCache() {
        val row = catalog.first()
        val before = RemoteMenu(directory.root) { page(listOf(row, catalog.last())) }.refresh()
        val filter = MenuQuery(row.campus, row.kind, row.place, row.name)
        val menus = RemoteMenu(directory.root) { path ->
            val params = path.substringAfter("?").split("&").associate {
                it.substringBefore("=") to URLDecoder.decode(it.substringAfter("="), "UTF-8")
            }
            assertEquals(row.kind, params["kind"])
            assertEquals(row.place, params["place"])
            assertEquals(row.campus, params["campus"])
            assertEquals(6, params.size)
            when (params["q"]) {
                row.name -> page(listOf(row))
                "空白 + & 值" -> page(emptyList())
                else -> error("unexpected keyword")
            }
        }
        assertEquals(listOf(row), menus.query(filter).items)
        assertTrue(menus.query(filter.copy(q = "空白 + & 值")).items.isEmpty())
        assertEquals(before, menus.cached())
    }

    @Test fun inconsistentPagesOrTimeoutKeepPreviousSnapshot() {
        val old = RemoteMenu(directory.root) { page(listOf(catalog.last())) }.refresh()
        val first = page(catalog.take(100), total = 101)
        val last = listOf(catalog[100])
        val failures = listOf<() -> String>(
            { page(last, 101, 100, "changed") },
            { page(last, 102, 100) },
            { page(emptyList(), 101, 100) },
            { page(last, 101, 99) },
            { page(listOf(catalog.first()), 101, 100) },
            { throw SocketTimeoutException() },
            { "{" }
        )
        for (failure in failures) {
            val menus = RemoteMenu(directory.root) { path ->
                if (path.endsWith("offset=0")) first else failure()
            }
            assertThrows(Exception::class.java) { menus.refresh() }
            assertEquals(old, menus.cached())
        }
        val updated = RemoteMenu(directory.root) { page(last, version = "updated") }.refresh()
        assertEquals(updated, RemoteMenu(directory.root).cached())
    }

    @Test fun unsafeRowsAndEmptyFullRefreshCannotOverwriteCache() {
        val item = catalog.first()
        val before = RemoteMenu(directory.root) { page(listOf(item)) }.refresh()
        val invalid = listOf(
            item.copy(kind = "示例"),
            item.copy(status = "供应"),
            item.copy(knownFree = setOf("花生")),
            item.copy(price = -1.0),
            item.copy(id = ""),
            item.copy(url = "file:///untrusted")
        )
        for (rows in invalid.map { listOf(it) } + listOf(emptyList<Offer>())) {
            val menus = RemoteMenu(directory.root) { page(rows) }
            assertThrows(Exception::class.java) { menus.refresh() }
            assertEquals(before, menus.cached())
        }
        directory.root.listFiles()!!.single().writeText("damaged")
        assertNull(RemoteMenu(directory.root).cached())
    }
}
