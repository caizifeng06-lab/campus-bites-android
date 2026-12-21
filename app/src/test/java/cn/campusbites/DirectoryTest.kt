package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class DirectoryTest {
    private val a="11111111-0000-4000-8000-000000000001"
    private val b="11111111-0000-4000-8000-000000000002"
    private val f=MealScope("粤海","2026-12-21","午餐",budget=15,strict=true,exclude=setOf("花生"))
    private fun card(id:String)=obj("placeId" to id,"place" to "同名分店","campus" to f.campus,
        "kind" to "校内","available" to 0,"matched" to 0,"total" to 3,"pending" to 3,
        "hits" to emptyList<J>(),"covers" to emptyList<J>())
    private fun page(first:J,next:String="")=obj("version" to "v3","campus" to f.campus,
        "period" to f.period,"day" to f.day,"total" to 2,"items" to listOf(first),"nextCursor" to next)

    @Test fun separateOfferFiltersAndPersonalBudget() {
        val cfg=obj("catalog_version" to 4,"media_version" to 2,"config_version" to 1)
        val query=DirectoryFilter(q="  炒粉 ",price=10,onlyImages=true,placeName="一食堂",onlyActive=true)
        val data=query.request(f,cfg,"")
        assertEquals(1000,data.getInt("maxPriceCents"))
        assertEquals(15,data.getInt("budget"))
        assertTrue(data.getBoolean("strict"))
        assertEquals(listOf("花生"),data.strings("exclude"))
        assertEquals("炒粉",data.s("q"))
        assertEquals("一食堂",data.s("placeName"))
        assertTrue(data.getBoolean("onlyImages"))
        assertFalse(data.has("placeId"))
        assertFalse(data.has("cursor"))
        assertEquals(4,data.i("catalog_version"))
    }

    @Test fun sameNameDifferentPlacesAndMixedPages() {
        val first=DirectoryPage().append(page(card(a),"more"),f,DirectoryFilter())
        val second=first.append(page(card(b)),f,DirectoryFilter())
        assertEquals(listOf(a,b),second.rows.map{it.s("placeId")})
        for (bad in listOf(page(card(a)),page(card(b)).put("version","old"),
            page(card(b)).put("period","晚餐"),page(card(b)).put("total",4),
            page(card(b).put("campus","丽湖")),page(card(b)).put("nextCursor","more"))) {
            assertThrows(IllegalArgumentException::class.java){first.append(bad,f,DirectoryFilter())}
        }
    }

    @Test fun storeFilterCannotExposeOtherPlaces() {
        val request=DirectoryFilter(placeId=a)
        val foreignOffer=obj("id" to b,"placeId" to b,"campus" to f.campus,"kind" to "校内")
        val response=page(foreignOffer).put("total",1).put("store",card(a))
        assertThrows(IllegalArgumentException::class.java){DirectoryPage().append(response,f,request)}
    }

    @Test fun defaultPhotosAndNavigationStateRemainIndependent() {
        val state=DiscoveryState()
        assertTrue(state.photos)
        assertFalse(state.filter.onlyImages)
        state.term="抄手"
        val list=state.list
        state.enter(a)
        state.shop=state.shop.copy(q="面",stall="01")
        state.leave()
        assertEquals("抄手",state.term)
        assertSame(list,state.list)
        state.enter(b)
        assertEquals("",state.shop.q)
        assertEquals("",state.shop.stall)
        assertEquals(b,state.shop.placeId)
    }
}
