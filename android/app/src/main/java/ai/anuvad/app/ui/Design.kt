package ai.anuvad.app.ui

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import kotlin.math.*

val Orange = Color(0xFFF36B32)
val Ink = Color(0xFF202020)
@Composable fun AnuvadTheme(dark: Boolean, content: @Composable () -> Unit) {
    val scheme = if(dark) darkColorScheme(primary=Color(0xFFFF986D),onPrimary=Ink, background=Color(0xFF141414),surface=Color(0xFF202020),onBackground=Color(0xFFF5F5F5),onSurface=Color(0xFFF5F5F5),onSurfaceVariant=Color(0xFFB5B5B5),surfaceVariant=Color(0xFF292929),outlineVariant=Color(0xFF353535))
    else lightColorScheme(primary=Color(0xFFB94318),onPrimary=Color.White,background=Color(0xFFF5F5F5),surface=Color.White,onBackground=Color(0xFF171717),onSurface=Color(0xFF171717),onSurfaceVariant=Color(0xFF626262),surfaceVariant=Color(0xFFF5F5F5),outlineVariant=Color(0xFFE9E9E9))
    MaterialTheme(colorScheme=scheme, typography=Typography(), content=content)
}
@Composable fun SoftCard(modifier: Modifier=Modifier, content: @Composable ColumnScope.() -> Unit) {
    Surface(modifier,shape=RoundedCornerShape(26.dp),color=MaterialTheme.colorScheme.surface,shadowElevation=1.dp) { Column(Modifier.padding(20.dp),verticalArrangement=Arrangement.spacedBy(12.dp),content=content) }
}
@Composable fun PrimaryButton(text: String, modifier: Modifier=Modifier, enabled: Boolean=true, icon: ImageVector?=null, onClick: ()->Unit) {
    Button(onClick,modifier.heightIn(min=56.dp),enabled,shape=CircleShape,colors=ButtonDefaults.buttonColors(containerColor=Ink,contentColor=Color.White)) {
        if(icon != null) { Icon(icon,null,Modifier.size(20.dp)); Spacer(Modifier.width(10.dp)) }; Text(text,fontSize=15.sp,fontWeight=FontWeight.Medium)
    }
}
@Composable fun RoundIcon(icon: ImageVector, description: String, onClick: ()->Unit) {
    FilledIconButton(onClick,Modifier.size(48.dp),colors=IconButtonDefaults.filledIconButtonColors(containerColor=MaterialTheme.colorScheme.surface)) { Icon(icon,description,Modifier.size(22.dp)) }
}
@Composable fun WaveMark(modifier: Modifier=Modifier, color: Color=Orange) {
    Canvas(modifier) {
        val w=size.width; val h=size.height
        val path=Path().apply { moveTo(0f,h*.6f); lineTo(w*.15f,h*.6f); lineTo(w*.24f,h*.2f); lineTo(w*.36f,h*.86f); lineTo(w*.5f,h*.08f); lineTo(w*.65f,h*.86f); lineTo(w*.78f,h*.25f); lineTo(w*.87f,h*.6f); lineTo(w,h*.6f) }
        drawPath(path,color,style=Stroke(2.7.dp.toPx(),cap=StrokeCap.Round,join=StrokeJoin.Round))
    }
}
@Composable fun Wordmark() { Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(10.dp)) { WaveMark(Modifier.size(34.dp,30.dp)); Text("Anuvad",fontSize=27.sp,fontWeight=FontWeight.Medium,letterSpacing=(-1).sp); Text("AI",color=MaterialTheme.colorScheme.primary,fontSize=13.sp,fontWeight=FontWeight.Bold) } }
@Composable fun AudioWave(levels: State<Pair<Float,Float>>, modifier: Modifier=Modifier) {
    val description=androidx.compose.ui.res.stringResource(ai.anuvad.app.R.string.audio_activity)
    // Draw-phase state read avoids composing/layout at audio update frequency.
    Canvas(modifier.semantics { contentDescription=description }) {
        val (local,remote)=levels.value
        val amplitude=max(local,remote).coerceIn(0f,1f)
        val middle=size.height/2
        val count=41
        val gap=size.width/(count-1)
        val brush=Brush.verticalGradient(listOf(Orange,Color(0xFFFFC3AE)))
        for(i in 0 until count) {
            val shape=(sin(i*1.7f).absoluteValue*.7f+.3f)*sin((i+1f)/(count+1)*PI).toFloat()
            val height=if(amplitude<.005f) 2.dp.toPx() else (4.dp.toPx()+shape*amplitude*size.height*.88f)
            drawLine(brush,Offset(i*gap,middle-height/2),Offset(i*gap,middle+height/2),4.dp.toPx(),StrokeCap.Round)
        }
    }
}
@Composable fun NotebookArt(modifier: Modifier=Modifier) {
    Canvas(modifier) {
        val w=size.width;val h=size.height;val stroke=Stroke(2.dp.toPx(),cap=StrokeCap.Round,join=StrokeJoin.Round)
        val path=Path().apply { moveTo(w*.5f,h*.25f); cubicTo(w*.35f,h*.1f,w*.15f,h*.2f,w*.1f,h*.23f); lineTo(w*.1f,h*.75f); cubicTo(w*.25f,h*.66f,w*.4f,h*.67f,w*.5f,h*.82f); cubicTo(w*.6f,h*.67f,w*.75f,h*.66f,w*.9f,h*.75f); lineTo(w*.9f,h*.23f); cubicTo(w*.75f,h*.15f,w*.62f,h*.15f,w*.5f,h*.25f); lineTo(w*.5f,h*.82f) }
        drawPath(path,Color(0xFF888888),style=stroke)
        for(i in 0..8) { val x=w*(.22f+i*.07f); val bar=(.04f+sin(i*1.8f).absoluteValue*.13f)*h;drawLine(Orange,Offset(x,h*.47f-bar/2),Offset(x,h*.47f+bar/2),3.dp.toPx(),StrokeCap.Round) }
    }
}
fun duration(ms: Long): String { val sec=(ms/1000).coerceAtLeast(0);return "%02d:%02d".format(sec/60,sec%60) }
fun languageName(code: String)=when(code) { "mr-IN"->"मराठी";"hi-IN"->"हिन्दी";else->"English" }
