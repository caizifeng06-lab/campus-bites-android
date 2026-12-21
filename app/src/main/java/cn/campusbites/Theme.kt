package cn.campusbites

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.saveable.LocalSaveableStateRegistry
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

val Jade = Color(0xFFB6362C)
val Ink = Color(0xFF252125)
val Muted = Color(0xFF635E60)
val Mint = Color(0xFFFCECE7)

private val palette = lightColorScheme(
    primary = Jade, onPrimary = Color.White, primaryContainer = Mint, onPrimaryContainer = Jade,
    secondary = Jade, onSecondary = Color.White, secondaryContainer = Mint, onSecondaryContainer = Ink,
    background = Color.White, onBackground = Ink, surface = Color.White, onSurface = Ink,
    surfaceVariant = Color(0xFFF8F6F4), onSurfaceVariant = Muted,
    outline = Color(0xFF877B79), outlineVariant = Color(0xFFEAE4E1),
    error = Color(0xFFA03C17), onError = Color.White, errorContainer = Color(0xFFFFF0E5)
)

private fun type(size: Int, height: Int, weight: FontWeight = FontWeight.Normal) =
    TextStyle(fontSize = size.sp, lineHeight = height.sp, fontWeight = weight, letterSpacing = 0.sp)

private val mealType = Typography(
    headlineLarge = type(22, 30, FontWeight.Bold),
    headlineMedium = type(22, 30, FontWeight.Bold),
    headlineSmall = type(20, 28, FontWeight.SemiBold),
    titleLarge = type(21, 29, FontWeight.Bold),
    titleMedium = type(16, 24, FontWeight.SemiBold),
    titleSmall = type(14, 21, FontWeight.SemiBold),
    bodyLarge = type(15, 23),
    bodyMedium = type(15, 22),
    bodySmall = type(13, 20),
    labelLarge = type(15, 21, FontWeight.SemiBold),
    labelMedium = type(13, 19, FontWeight.Medium),
    labelSmall = type(12, 18, FontWeight.Medium)
)

@Composable
fun MealTheme(content: @Composable () -> Unit) {
    // Even framework fields and scroll positions must not serialize page data into activity state.
    CompositionLocalProvider(LocalSaveableStateRegistry provides null) {
        MaterialTheme(colorScheme = palette, typography = mealType, content = content)
    }
}

private val mealButtonShape = RoundedCornerShape(14.dp)
private val buttonInsets = PaddingValues(horizontal = 14.dp, vertical = 12.dp)

@Composable
fun Primary(
    text: String, modifier: Modifier = Modifier, enabled: Boolean = true, action: () -> Unit
) {
    MealAction(text,modifier,enabled,primary=true,action=action)
}

@Composable
internal fun MealAction(text:String,modifier:Modifier,enabled:Boolean,primary:Boolean,
                        enlarged:Boolean=false,action:()->Unit) {
    val insets=if(enlarged) PaddingValues(horizontal=10.dp,vertical=6.dp) else buttonInsets
    val label: @Composable () -> Unit = {
        Text(text,if(enlarged) Modifier.fillMaxWidth() else Modifier,textAlign=TextAlign.Center)
    }
    if(primary) Button(
        onClick = action, enabled = enabled, shape = mealButtonShape, contentPadding = insets,
        modifier = modifier.defaultMinSize(minWidth = 48.dp).heightIn(min = 50.dp)
    ) { label() }
    else OutlinedButton(
        onClick = action, enabled = enabled, shape = mealButtonShape, contentPadding = insets,
        colors = ButtonDefaults.outlinedButtonColors(contentColor = Ink),
        border = BorderStroke(1.dp, if (enabled) Color(0xFFCFC4BF) else palette.outlineVariant),
        modifier = modifier.defaultMinSize(minWidth = 48.dp).heightIn(min = 50.dp)
    ) { label() }
}

@Composable
fun Secondary(
    text: String, modifier: Modifier = Modifier, enabled: Boolean = true, action: () -> Unit
) {
    MealAction(text,modifier,enabled,primary=false,action=action)
}
