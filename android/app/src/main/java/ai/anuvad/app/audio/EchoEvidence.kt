package ai.anuvad.app.audio

import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.*

/** Detector only: WebRTC owns AEC. Compares real captured PCM with the decoded
 * playback reference; bounded RAM, no recording, embeddings or volume-only gate. */
class EchoEvidence {
    private val reference=FloatArray(4000)
    private val microphone=FloatArray(320)
    private var rp=0;private var rn=0;private var mp=0;private var mn=0
    private var since=0
    private var previousMic=0f;private var previousReference=0f
    @Volatile var coherence=0f;private set
    @Volatile var likelyEcho=false;private set
    @Volatile var microphoneRms=0f;private set

    @Synchronized fun feed(data:ByteBuffer,bits:Int,rate:Int,channels:Int,frames:Int,playback:Boolean){
        if(bits!=16 || channels<1 || rate<2000)return
        val buffer=data.asReadOnlyBuffer().order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
        val count=min(frames,buffer.remaining()/channels)
        val stride=max(1,rate/2000)
        var start=0
        while(start+stride<=count){
            var sum=0f
            for(i in start until start+stride)for(c in 0 until channels)sum+=buffer.get(i*channels+c).toFloat()
            val sample=sum/(32768f*channels*stride)
            if(playback){
                val filtered=sample-previousReference;previousReference=sample
                reference[rp]=filtered;rp=(rp+1)%reference.size;rn=min(rn+1,reference.size)
            }else{
                val filtered=sample-previousMic;previousMic=sample
                microphone[mp]=filtered;mp=(mp+1)%microphone.size;mn=min(mn+1,microphone.size);since++
            }
            start+=stride
        }
        if(!playback && since>=160){since=0;compare()}
    }
    private fun compare(){
        if(mn<microphone.size || rn<microphone.size){coherence=0f;likelyEcho=false;return}
        val mic=FloatArray(microphone.size){microphone[(mp+it)%microphone.size]}
        var energy=0.0
        for(x in mic)energy+=x*x
        microphoneRms=sqrt(energy/mic.size).toFloat()
        if(energy<1e-8){coherence=0f;likelyEcho=false;return}
        val ref=FloatArray(rn){reference[(rp-rn+reference.size+it)%reference.size]}
        val squares=DoubleArray(ref.size+1)
        for(i in ref.indices)squares[i+1]=squares[i]+ref[i]*ref[i]
        var best=0.0
        var bestOffset=0
        // Half-millisecond lag search; called by the bounded background worker.
        for(offset in 0..ref.size-mic.size){
            val refEnergy=squares[offset+mic.size]-squares[offset]
            if(refEnergy<1e-8)continue
            var dot=0.0
            for(i in mic.indices)dot+=mic[i]*ref[offset+i]
            val score=abs(dot)/sqrt(refEnergy*energy)
            if(score>best){best=score;bestOffset=offset}
        }
        for(offset in max(0,bestOffset-4)..min(ref.size-mic.size,bestOffset+4)){
            val refEnergy=squares[offset+mic.size]-squares[offset]
            if(refEnergy<1e-8)continue
            var dot=0.0
            for(i in mic.indices)dot+=mic[i]*ref[offset+i]
            best=max(best,abs(dot)/sqrt(refEnergy*energy))
        }
        coherence=best.coerceIn(0.0,1.0).toFloat()
        likelyEcho=coherence>=(if(likelyEcho).72f else .90f)
    }
    @Synchronized fun reset(){reference.fill(0f);microphone.fill(0f);rp=0;rn=0;mp=0;mn=0;since=0;previousMic=0f;previousReference=0f;coherence=0f;likelyEcho=false;microphoneRms=0f}
}
