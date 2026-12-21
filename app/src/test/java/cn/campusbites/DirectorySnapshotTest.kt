package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class DirectorySnapshotTest {
    private val scope=MealScope("粤海","2026-12-21","午餐")
    private val first="11111111-0000-4000-8000-000000000001"
    private val east="22222222-0000-4000-8000-000000000001"
    private val west="22222222-0000-4000-8000-000000000002"
    private val second="11111111-0000-4000-8000-000000000002"
    private fun cfg()=obj("schema_version" to 2,"catalog_version" to 11,"media_version" to 3,
        "config_version" to 4,"rating_version" to 2,"campus" to scope.campus)
    private fun client(vararg offers:J)=Bites().apply{
        accept(Snapshot(cfg(),scope,J(),J(),offers.toList()))
    }
    private fun dish(id:String=first,shop:String=east)=obj("id" to id,"campus" to scope.campus,
        "kind" to "校内","placeId" to shop,"place" to "同名食堂","stall" to "二层","windowId" to null,
        "source" to "合成目录","revision" to 3,"status" to "待核实","supplyState" to "pending",
        "priceCents" to null,"name" to "清汤抄手","spec" to "单份")
    private fun card(shop:String=east,vararg hits:J)=obj("placeId" to shop,"place" to "同名食堂",
        "campus" to scope.campus,"kind" to "校内","total" to 1,"available" to 0,"matched" to 0,
        "hits" to hits.toList(),"hitCount" to hits.size,"covers" to emptyList<J>())
    private fun page(vararg items:J)=cfg().apply{
        put("version","directory-token");put("items",A(items.toList()));put("total",items.size)
        put("nextCursor","");put("period",scope.period);put("day",scope.day)
    }
    private fun request(filter:DirectoryFilter=DirectoryFilter())=filter.request(scope,cfg(),"")
    private fun changed(client:Bites,reply:J,body:J=request()){
        val failure=assertThrows(CloudError::class.java){client.acceptDirectory(body,reply)}
        assertEquals(409,failure.status)
    }

    @Test fun emptyMenuCannotHidePopulatedDirectoryOrTheReverse(){
        changed(client(),page(card(east,dish())))
        changed(client(dish()),page())
        changed(client(dish(),dish(second,west)),page(card(east,dish())))
    }

    @Test fun trueEmptyNearbyAndFilteredResultsAreNotConflicts(){
        client().acceptDirectory(request(),page())
        val b=client(dish())
        b.acceptDirectory(request(DirectoryFilter(nearby=true)),page())
        b.acceptDirectory(request(DirectoryFilter(q="炸酱面")),page())
        b.acceptDirectory(request(DirectoryFilter(onlyActive=true)),page())
        b.acceptDirectory(request(DirectoryFilter(onlyImages=true)),page())
        b.acceptDirectory(request(DirectoryFilter(delivery=true)),page())
        b.acceptDirectory(request(DirectoryFilter(price=8)),page())
        b.acceptDirectory(request(DirectoryFilter(placeId=east,q="其他菜")),page().put("store",card(east)))
    }

    @Test fun branchIdentityAndRevisionMustMatchEvenForSearchHits(){
        val b=client(dish(),dish(second,west))
        val filter=request(DirectoryFilter(q="抄手"))
        b.acceptDirectory(filter,page(card(east,dish())))
        changed(b,page(card(west,dish())),filter)
        changed(b,page(card(west,dish(first,west))),filter)
        changed(b,page(card(east,dish().put("revision",4))),filter)
        changed(b,page(card(east,dish().put("stall","楼下"))),filter)
        changed(b,page(card(east,dish().put("spec","双份"))),filter)
        changed(b,page(card(east,dish()).put("covers",A().put(obj("offerId" to second)))),filter)
    }

    @Test fun sameNamedOtherShopCannotSupplyStoreRows(){
        val b=client(dish(),dish(second,west))
        val query=request(DirectoryFilter(placeId=east))
        b.acceptDirectory(query,page(dish()).put("store",card(east,dish())))
        changed(b,page(dish(second,east)).put("store",card(east,dish())),query)
        changed(b,page(dish(second,west)).put("store",card(west,dish(second,west))),query)
        changed(b,page().put("store",card(east)),query)
    }

    @Test fun staleScopeRequestOrRatingMustNotPoisonNextRetry(){
        val b=client(dish())
        fun valid()=page(card(east,dish()))
        changed(b,valid().put("day","2026-12-20"))
        changed(b,valid().put("period","晚餐"))
        changed(b,valid().put("campus","丽湖"))
        changed(b,valid(),request().put("day","2026-12-20"))
        for(key in pins){
            changed(b,valid().put(key,99))
            changed(b,valid(),request().put(key,99))
        }
        changed(b,valid().put("rating_version",1))
        changed(b,page().put("rating_version",8))
        b.acceptDirectory(request(),valid().put("rating_version",3))
        changed(b,valid())
    }

    @Test fun unfilteredTotalsArePerKindAndNotPerPageOrEligibility(){
        val expired=dish().put("status","待核实").put("supplyState","expired").put("priceCents",1100)
        val nearby=dish(second,west).put("kind","周边")
        val b=client(expired,nearby)
        b.acceptDirectory(request(),page(card(east,expired)))
        b.acceptDirectory(request(DirectoryFilter(nearby=true)),page(card(west,nearby).put("kind","周边")))
        val paged=client(expired,dish(second,west))
        paged.acceptDirectory(request(),page(card(east,expired)).put("total",2).put("nextCursor","more"))
        changed(paged,page(card(east,expired).put("total",2)).put("total",2).put("nextCursor","more"))
    }

    @Test fun emptyMenuRetainsScopeAndVersionWithoutEquatingDifferentTokens(){
        val b=client()
        b.menu=DirectorySnapshot(emptyList(),page().put("version","menu-token").put("rating_version",4))
        changed(b,page())
        b.acceptDirectory(request(),page().put("rating_version",4))
        for(field in pins){
            b.menu=DirectorySnapshot(emptyList(),page().put(field,8))
            changed(b,page().put("rating_version",4))
        }
        b.menu=DirectorySnapshot(emptyList(),page().put("period","晚餐"))
        changed(b,page().put("rating_version",4))
    }

    @Test fun filteredStoreUsesHitCountAndNotItsFullSize(){
        val b=client(dish(),dish(second))
        val result=page(dish()).put("store",card(east,dish()).put("total",2))
        val filter=request(DirectoryFilter(q="抄手",placeId=east))
        b.acceptDirectory(filter,result)
        changed(b,result,request(DirectoryFilter(sort="价格升序",placeId=east)))
        changed(b,result.put("total",2),filter)
    }

    @Test fun mixedConfigurationCampusAndDuplicateHitsAreRejected(){
        val b=client(dish())
        b.cfg=cfg().put("campus","丽湖")
        changed(b,page(card(east,dish())))
        val both=client(dish(),dish(second))
        changed(both,page(card(east,dish(),dish()).put("total",2)))
    }
}
