package cn.campusbites

/** Keep the full-menu identity index with the rows, including the header of a valid empty page.
 * readMenu builds it off the UI thread. The two endpoints have different opaque paging tokens.
 */
internal class DirectorySnapshot(private val rows:List<J>,private val header:J?=null):AbstractList<J>(){
    override val size get()=rows.size
    override fun get(index:Int)=rows[index]
    private val byId=rows.associateBy{it.id()}
    private val stores=rows.groupBy{it.s("kind")}.mapValues{(_,offers)->offers.groupBy{it.s("placeId")}}

    private fun verify(ok:Boolean){
        if(!ok)throw CloudError(409,"changed")
    }

    fun check(cfg:J,scope:MealScope,request:J,reply:J){
        fun sameMeal(value:J)=value.s("campus")==scope.campus && value.s("day")==scope.day &&
            value.s("period")==scope.period
        checkPins(cfg,reply)
        verify(cfg.s("campus")==scope.campus && sameMeal(request) && sameMeal(reply))
        verify(pins.all{
            val value=request.opt(it)
            (value is Int || value is Long) && request.optLong(it)==cfg.optLong(it)
        })
        header?.let{
            checkPins(cfg,it)
            verify(sameMeal(it))
            ratingFloor(reply,ratingFloor(it))
        }
        val kind=request.s("kind")
        val selected=request.s("placeId")
        val groups=stores[kind].orEmpty()
        // Sorting and personal matching influence order/counts, never directory membership.
        val filtered=listOf("q","placeName","category","stall").any{request.s(it).isNotBlank()} ||
            listOf("onlyImages","onlyActive","delivery").any{request.optBoolean(it)} || request.has("maxPriceCents")
        val total=reply.opt("total") as? Int ?: throw CloudError(409,"changed")
        val batch=reply.rows()
        verify(reply.optJSONArray("items")!=null && total>=0 && batch.size<=total && (total==0)==batch.isEmpty())

        fun bound(id:String,place:String):J{
            val row=byId[id] ?: throw CloudError(409,"changed")
            verify(row.s("placeId")==place && row.s("campus")==scope.campus && row.s("kind")==kind)
            return row
        }
        fun offer(hit:J,place:String){
            val original=bound(hit.id(),place)
            // Eligibility, media expiry and pricing may change with time. Compare stable identities.
            verify(listOf("campus","kind","placeId","place","windowId","stall","name","spec","revision")
                .all{original.opt(it)==hit.opt(it)})
        }
        fun card(store:J):Int{
            val place=store.s("placeId")
            val offers=groups[place] ?: throw CloudError(409,"changed")
            verify(store.s("campus")==scope.campus && store.s("kind")==kind &&
                store.s("place")==offers.first().s("place") && store.opt("total")==offers.size)
            val count=store.opt("hitCount") as? Int ?: throw CloudError(409,"changed")
            val hits=store.rows("hits")
            verify(count in 0..offers.size && (filtered || count==offers.size) && hits.size==minOf(count,2))
            verify(hits.distinctBy{it.id()}.size==hits.size)
            hits.forEach{offer(it,place)}
            store.rows("covers").forEach{bound(it.s("offerId"),place)}
            return count
        }
        if(selected.isEmpty()){
            verify(total<=groups.size && (filtered || total==groups.size))
            batch.forEach{verify(card(it)>0)}
        }else{
            val store=reply.o("store")
            verify(store.s("placeId")==selected && card(store)==total)
            batch.forEach{offer(it,selected)}
        }
    }
}
