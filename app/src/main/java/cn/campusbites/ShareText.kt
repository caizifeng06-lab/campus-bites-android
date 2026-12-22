package cn.campusbites

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context

internal fun shareText(kind:String,code:String):String {
    val title=when(kind){"rooms"->"一起吃";"lists"->"爱吃清单";"plans"->"每日菜单";else->error("kind")}
    val label=if(kind=="rooms")"房间码" else "分享码"
    return "食间 · $title\ncampusbites://open/$kind/$code\n$label $code"
}

// Parse complete lines only. A conflicting target, mismatched title or foreign host rejects the envelope.
internal fun shareCode(kind:String,input:String):String? {
    if(input.length>512 || input.isBlank())return null
    val title=when(kind){"lists"->setOf("爱吃清单","清单");"plans"->setOf("每日菜单");"rooms"->setOf("一起吃");else->return null}
    val prefix="campusbites://open/$kind/"
    val label=if(kind=="rooms")"房间码 " else "分享码 "
    val re=if(kind=="rooms")Regex("[A-HJ-NP-Z2-9]{8}",RegexOption.IGNORE_CASE) else Regex("[0-9A-Fa-f]{16}")
    val lines=input.lines().map{it.trim()}.filter{it.isNotEmpty()}
    val values=mutableSetOf<String>()
    for((i,line) in lines.withIndex()){
        val token=when{
            i==0 && title.any{line=="食间 · $it"} -> continue
            line.startsWith(prefix)->line.removePrefix(prefix)
            line.startsWith(label)->line.removePrefix(label)
            else -> line
        }
        if(!token.all{it.code<=127} || !re.matches(token))return null
        values+=token.uppercase()
    }
    return values.singleOrNull()
}

internal fun copyShare(context:Context,kind:String,code:String){
    val clip=ClipData.newPlainText("食间",shareText(kind,code))
    clip.description.extras=android.os.PersistableBundle().apply{putBoolean("android.content.extra.IS_SENSITIVE",true)}
    context.getSystemService(ClipboardManager::class.java).setPrimaryClip(clip)
}
