package ai.anuvad.app.model
import ai.anuvad.app.audio.EchoEvidence
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.*
import org.junit.Assert.*
import org.junit.Test

class EchoEvidenceTest {
    private fun pcm(x:FloatArray)=ByteBuffer.allocate(x.size*2).order(ByteOrder.LITTLE_ENDIAN).apply {x.forEach {putShort((it.coerceIn(-1f,1f)*32767).toInt().toShort())};flip()}
    private fun voice(n:Int,phase:Double=0.0)=FloatArray(n){i->(.2*sin(.11*i+phase)*(.6+.4*sin(.0013*i))+.12*sin(.047*i+.000004*i*i+phase)).toFloat()}
    @Test fun recognizesDelayedScaledPlaybackWithoutDependingOnVolume(){
        val g=EchoEvidence();val ref=voice(32000)
        g.feed(pcm(ref),16,16000,1,ref.size,true)
        val captured=ref.copyOfRange(26000,30096).map {it*.3f}.toFloatArray()
        g.feed(pcm(captured),16,16000,1,captured.size,false)
        assertTrue("Measured correlation ${g.coherence}",g.likelyEcho)
    }
    @Test fun independentStudentSpeechIsNotPlaybackEcho(){
        val g=EchoEvidence();val ref=voice(32000)
        g.feed(pcm(ref),16,16000,1,ref.size,true)
        val student=FloatArray(4096){i->(.2*sin(.071*i+.000023*i*i)+.15*cos(.029*i)).toFloat()}
        g.feed(pcm(student),16,16000,1,student.size,false)
        assertFalse(g.likelyEcho)
        g.reset();assertEquals(0f,g.coherence)
    }
}
