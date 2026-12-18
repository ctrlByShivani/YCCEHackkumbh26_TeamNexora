package ai.anuvad.app.model
import ai.anuvad.app.audio.BargeInGate
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test

class BargeInGateTest {
    private fun event(turn:Long,seq:Long,type:String,key:String,value:String)=WireEvent(session_id="s",turn_id=turn,sequence=seq,type=type,payload=buildJsonObject {put(key,value)})
    @Test fun lockedSpeakerCanMuteImmediatelyAndLateSpeakingCannotUndoIt(){
        val g=BargeInGate();g.receive(event(2,1,"state","state","speaking"),0)
        g.candidate(100);assertTrue(g.muted)
        g.receive(event(2,2,"state","state","speaking"),150);assertTrue(g.muted)
        g.receive(event(2,3,"playback","action","resume"),300);assertFalse(g.muted)
    }
    @Test fun uncertainCandidateHasBoundedMuteAndDoesNotAdvanceGeneration(){
        val g=BargeInGate();g.candidate(10);assertTrue(g.muted)
        g.tick(1210);assertFalse(g.muted);assertEquals(0,g.turn)
    }
    @Test fun rejectCannotUndoConfirmedCancellationAndOldAudioCannotResume(){
        val g=BargeInGate();g.manual()
        g.receive(event(0,1,"playback","action","resume"),10);assertTrue(g.muted)
        g.receive(event(0,2,"state","state","speaking"),20);assertTrue(g.muted)
        g.receive(event(1,3,"state","state","speaking"),30);assertFalse(g.muted)
        g.receive(event(0,4,"state","state","speaking"),40);assertFalse(g.muted)
    }
}
