package cn.campusbites

import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.withTransform

private inline fun DrawScope.inSquare(units: Float, crossinline paint: DrawScope.() -> Unit) {
    val side = size.minDimension
    if (side <= 0f) return
    withTransform({
        translate((size.width - side) / 2f, (size.height - side) / 2f)
        scale(side / units, side / units, Offset.Zero)
    }) { paint() }
}

private fun DrawScope.spark(x: Float, y: Float, radius: Float, color: Color) {
    val sharp = Path().apply {
        moveTo(x, y - radius)
        val bend = radius * .22f
        cubicTo(x + bend, y - bend, x + bend, y - bend, x + radius, y)
        cubicTo(x + bend, y + bend, x + bend, y + bend, x, y + radius)
        cubicTo(x - bend, y + bend, x - bend, y + bend, x - radius, y)
        cubicTo(x - bend, y - bend, x - bend, y - bend, x, y - radius)
        close()
    }
    drawPath(sharp, color)
}

@Composable
internal fun AiSpark(modifier: Modifier = Modifier, color: Color = Jade) {
    Canvas(modifier) {
        inSquare(24f) {
            spark(13.5f, 10.5f, 10.5f, color)
            spark(4.5f, 19.5f, 4.5f, color)
        }
    }
}

@Composable
internal fun AiMascot(modifier: Modifier = Modifier) {
    Canvas(modifier) {
        inSquare(240f) {
            val apricot = Color(0xFFFFA369)
            spark(181f, 39f, 18f, apricot)
            spark(205f, 66f, 9f, apricot)
            spark(35f, 172f, 16f, apricot)

            // The far edge of the orbit disappears behind the star.
            val orbit = Path().apply {
                moveTo(144f, 99f)
                cubicTo(235f, 79f, 259f, 117f, 172f, 160f)
                cubicTo(211f, 136f, 261f, 86f, 144f, 109f)
                close()
            }
            drawPath(orbit, Color(0xFFFFD5C1))

            val body = Path().apply {
                moveTo(102f, 45f)
                cubicTo(107f, 30f, 122f, 30f, 128f, 45f)
                cubicTo(143f, 81f, 151f, 91f, 193f, 109f)
                cubicTo(208f, 115f, 209f, 130f, 193f, 136f)
                cubicTo(152f, 152f, 146f, 163f, 128f, 201f)
                cubicTo(122f, 215f, 108f, 216f, 102f, 201f)
                cubicTo(85f, 163f, 77f, 152f, 38f, 136f)
                cubicTo(21f, 129f, 22f, 115f, 38f, 109f)
                cubicTo(78f, 93f, 86f, 83f, 102f, 45f)
                close()
            }
            drawPath(body, Brush.verticalGradient(
                listOf(Color(0xFFFFBD83), Color(0xFFFF805C), Color(0xFFEE4938), Color(0xFFFF9B7A)),
                33f, 212f
            ))
            clipPath(body) {
                drawCircle(Brush.radialGradient(
                    listOf(Color(0x80FFF2BA), Color(0x00FFF2BA)), Offset(83f, 67f), 76f
                ), 76f, Offset(83f, 67f))
                drawPath(body, Color.White.copy(alpha = .12f), style = Stroke(14f))
                drawPath(body, Color.White.copy(alpha = .3f), style = Stroke(5f))
            }
            drawPath(body, Color.White.copy(alpha = .9f), style = Stroke(1.6f))

            for (eye in listOf(95f, 135f)) {
                drawPath(Path().apply {
                    moveTo(eye - 8f, 114f)
                    cubicTo(eye - 7f, 103f, eye + 6f, 103f, eye + 8f, 114f)
                }, Color(0xFF51271E), style = Stroke(4f, cap = StrokeCap.Round))
                val cheek = if (eye < 115f) 84f else 146f
                drawOval(Color(0xFFFFBEA8), Offset(cheek - 7f, 121f), Size(14f, 6f))
            }
            val ribbon = Path().apply {
                moveTo(38f, 198f)
                cubicTo(97f, 200f, 204f, 155f, 226f, 117f)
                cubicTo(212f, 156f, 108f, 209f, 38f, 198f)
                close()
            }
            drawPath(ribbon, Brush.horizontalGradient(
                listOf(Color(0xFFFFE6DA), Color.White, Color(0xFFFFD5C1)), 38f, 226f
            ))
        }
    }
}
