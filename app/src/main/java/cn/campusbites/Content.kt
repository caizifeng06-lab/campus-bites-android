package cn.campusbites

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

@Composable
fun DishLine(b:Bites,item:J){
    Row(Modifier.fillMaxWidth().clickable(enabled=!b.busy){b.go(Route.Detail,item)}.padding(vertical=8.dp),
        horizontalArrangement=Arrangement.spacedBy(12.dp)){
        CloudPhoto(item.optJSONObject("media"),Modifier.size(70.dp))
        Column{
            Text(item.s("name"),style=MaterialTheme.typography.titleMedium)
            Text(item.money()+" · "+item.s("status"),color=Jade)
            Text(item.location(),style=MaterialTheme.typography.bodySmall,color=Muted)
        }
    }
}

@Composable
fun Marks(b:Bites,x:J){
    Row(horizontalArrangement=Arrangement.spacedBy(8.dp)){
        Secondary(if(x.id() in b.me.strings("favorites"))"已收藏" else "收藏",enabled=!b.busy){b.go(Route.Favorite,x)}
        Secondary("避雷",enabled=!b.busy){b.go(Route.Block,x)}
    }
}

@Composable
fun Content(b:Bites){
    val item=b.target.item
    Column(Modifier.fillMaxSize().verticalScroll(b.scroll()).padding(18.dp),verticalArrangement=Arrangement.spacedBy(10.dp)){
        Text(b.route.title,style=MaterialTheme.typography.headlineMedium)
        when(b.route){
            Route.Home->{
                Text("本餐条件")
                Text(b.f.campus+" · "+b.f.period+" · ¥"+b.rank.o("effective").i("budget"))
                Primary("换一批",enabled=!b.busy){b.batch()}
                if(b.rank.rows().isEmpty())Text(b.rank.s("message"))
                b.rank.rows().forEach{x->
                    DishLine(b,x)
                    Marks(b,x)
                }
                Secondary("比较"){b.go(Route.Compare)}
                Secondary("退出"){b.logout()}
            }
            Route.Discover->b.menu.take(30).forEach{DishLine(b,it)}
            Route.Compare->b.comparison.rows().forEach{DishLine(b,it)}
            Route.Detail->if(item!=null){
                DishLine(b,item)
                Marks(b,item)
                Secondary("确认吃过"){b.go(Route.Eat,item)}
                Secondary("纠错"){b.go(Route.Correction,item)}
            }
            Route.Favorite,Route.Block->if(item!=null){
                DishLine(b,item)
                val favorite=b.route==Route.Favorite
                val enable=item.id() !in b.me.strings(if(favorite)"favorites" else "blocked")
                Primary("确认"+(if(enable)"" else "取消")+b.route.title,enabled=!b.busy){b.mark(item,favorite,enable)}
            }
            Route.Mine->{
                Text(b.me.s("user"))
                Secondary("退出登录"){b.logout()}
            }
            Route.Records->b.me.rows("meals").forEach{Text(it.s("name"))}
            else->Text(b.me.s("user"))
        }
    }
}
