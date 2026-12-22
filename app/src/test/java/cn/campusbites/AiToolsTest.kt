package cn.campusbites

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class AiToolsTest {
    private val offerId="01234567-89ab-4cde-a123-456789abcdef"
    private val scope=MealScope("粤海","2026-12-21","午餐",budget=15,exclude=setOf("花生"),
        strict=true,action="replace",previous="old",skipped=listOf("old"),seen=setOf("new"))
    private val cfg=obj("catalog_version" to 1,"media_version" to 3,"config_version" to 4,
        "server_time" to 100,"tags" to listOf("清淡","不辣","少油"),"allergens" to listOf("花生","海鲜"),
        "categories" to listOf("面食","饭类"))
    private val item=obj("name" to "清汤抄手","id" to offerId,"priceCents" to 950,"revision" to 3,
        "place" to "一食堂","campus" to scope.campus,"source" to "菜单","kind" to "校内",
        "status" to "供应","checked" to scope.day,"period" to scope.period,
        "verifiedAt" to 90,"expiresAt" to 110,"tags" to listOf("不辣"),"knownFree" to listOf("花生"))
    private fun reply():J {
        val returned=aiToolScope(scope,cfg)
        returned.remove("budget")
        returned.put("budgetCents",950)
        return obj("version" to 1,"scope" to returned,"tools" to listOf("search_meals","prepare_favorite"),
            "action" to "favorite","items" to listOf(item))
    }
    @Test fun dislikesAndLowerCeilingStayVisibleAndChecked(){
        val r=reply().put("avoidedTags",A(listOf("清淡"))).put("requestedBudgetCents",2000)
        val result=aiToolResult(r,scope,cfg,1500)
        assertTrue(result.conditions.contains("本餐上限"))
        assertTrue(result.conditions.contains("不选清淡"))
        item.put("tags",A(listOf("不辣","清淡")))
        assertTrue(runCatching{aiToolResult(r,scope,cfg,1500)}.isFailure)
        assertTrue(toolError(CloudError(400,"bad_tool_arguments")).contains("条件"))
    }
    @Test fun rankRequestRetainsPinsSkipsAndPreciseBudget(){
        val request=aiToolScope(scope.withLimit(949),cfg)
        assertEquals(949,request.i("budgetCents"))
        assertEquals(4,request.i("config_version"))
        assertEquals("rank",request.s("action"))
        assertFalse(request.has("previous"))
        assertTrue(request.strings("seen").isEmpty())
        assertEquals(scope.skipped,request.strings("skipped"))
        assertEquals(scope.exclude,request.strings("exclude").toSet())
    }
    @Test fun strictWhitelistForTextLinksAndPlaceIds(){
        val turn=obj("id" to offerId,"version" to 1,"answer" to "可在应用内查看。")
        val speech=obj("version" to 1,"conversation" to turn,"tools" to listOf("answer_question"),
            "action" to "answer","items" to A())
        val routes=listOf(Route.Home,Route.Discover,Route.Records,Route.Manual,Route.Report,Route.Profile,
            Route.Marks,Route.Lists,Route.Plans,Route.Room,Route.Heat,Route.MyReviews,Route.History)
        for(route in routes){
            turn.put("entry",route.link)
            assertEquals(route,aiConversation(speech).entry?.route)
        }
        for(bad in listOf("rating-queue","review","campusbites://open/report","https://example.org","logout",123)){
            turn.put("entry",bad)
            assertTrue(runCatching{aiConversation(speech)}.isFailure)
        }
        val places=reply().put("tools",A(listOf("list_places"))).put("action","choose")
        item.put("placeId","not-an-id")
        assertTrue(runCatching{aiToolResult(places,scope,cfg,1500)}.isFailure)
    }
    @Test fun onlyVerifiedOffersAndTighterLimitsMayBeActedOn(){
        val choice=aiToolResult(reply(),scope,cfg,1500)
        assertEquals(950,choice.scope.limitCents)
        assertTrue(choice.scope.strict)
        assertEquals(scope.exclude,choice.scope.exclude)
        assertEquals(offerId,choice.items.single().id())
        fun reject(change:(J)->Unit){
            val bad=J(reply().toString()).also(change)
            assertTrue(runCatching{aiToolResult(bad,scope,cfg,1500)}.isFailure)
        }
        reject { it.o("scope").put("budgetCents",1501) }
        reject { it.o("scope").put("strict",false) }
        reject { it.o("scope").put("exclude",A()) }
        reject { it.o("scope").put("media_version",0) }
        reject { it.rows().first().put("priceCents",951) }
        reject { it.rows().first().put("expiresAt",99) }
        reject { it.rows().first().put("status","售罄") }
        reject { it.rows().first().put("knownFree",A()) }
        reject { it.getJSONArray("items").put(item) }
        reject { it.getJSONArray("tools").put("delete_user") }
        reject { it.put("action","meal") }
    }

    @Test fun keepAdditionalCategoriesAndPreviousStoresEvenOnEmptyResults(){
        val r=reply().put("tools",A(listOf("list_places"))).put("action","choose").put("items",A())
        r.o("scope").put("avoidCategories",A(listOf("面食"))).put("yesterdayPlace",true)
        val parsed=aiToolResult(r,scope,cfg,1500)
        assertTrue(parsed.items.isEmpty())
        assertTrue(parsed.scope.yesterdayPlace)
        assertEquals(setOf("面食"),parsed.scope.avoidCategories)
        assertTrue(parsed.summary.contains("面食"))
    }

    @Test fun compareOnlyWhenIdenticalSpecificationsAndVerifyCents(){
        val second=J(item.toString()).put("id",offerId.replaceFirst("0","1")).put("priceCents",949)
        val pair=reply().put("items",A(listOf(item,second))).put("tools",A(listOf("search_meals","compare_meals")))
            .put("action","choose").put("differenceCents",J.NULL)
        assertTrue(aiToolResult(pair,scope,cfg,1500).summary.contains("规格"))
        item.put("spec","份")
        second.put("spec","份")
        pair.put("differenceCents",1)
        assertTrue(aiToolResult(pair,scope,cfg,1500).summary.contains("0.01"))
        pair.put("differenceCents",-1)
        assertTrue(runCatching{aiToolResult(pair,scope,cfg,1500)}.isFailure)
    }

    @Test fun confirmedRequirementsAreNotRepeatedAsPreferences(){
        val r=reply()
        r.o("scope").put("light",true).put("softLikes",A(listOf("清淡","不辣","少油")))
        item.put("tags",A(listOf("清淡","不辣","少油")))
        val result=aiToolResult(r,scope,cfg,1500)
        assertTrue(result.summary.contains("优先少油"))
        assertEquals(1,Regex("清淡").findAll(result.summary).count())
        assertEquals(1,Regex("不辣").findAll(result.summary).count())
        assertTrue(result.scope.light && result.scope.strict)
    }
}
