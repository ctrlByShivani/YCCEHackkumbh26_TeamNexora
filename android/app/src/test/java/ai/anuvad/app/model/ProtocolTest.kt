package ai.anuvad.app.model

import org.junit.Assert.*
import org.junit.Test
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.*

class ProtocolTest {
    @Test fun detectedContextUpdatesWithoutResettingConversation() {
        val s=Classroom(sessionId="s",turn=1)
        val e=WireEvent(session_id="s",turn_id=1,sequence=2,type="context",payload=buildJsonObject {put("subject","Computer Science");put("topic","Binary search");put("source","speech_cues")})
        val result=reduce(s,e)
        assertEquals("Computer Science",result.subject);assertEquals("Binary search",result.topic);assertEquals(s.captions,result.captions)
    }
    private val initial=Classroom(sessionId="s",turn=3,sequence=5)
    private fun event(type:String,turn:Long=3,seq:Long=6,payload:JsonObject=buildJsonObject{})=WireEvent(session_id="s",turn_id=turn,sequence=seq,type=type,payload=payload)
    @Test fun staleTurnCannotRestoreVisualsOrSpeech() {
        val c=reduce(initial,event("visual",2,payload=buildJsonObject {put("kind","code");put("content","stale")}))
        assertTrue(c.visuals.isEmpty());assertEquals(1,c.staleEvents);assertEquals(3,c.turn)
    }
    @Test fun duplicateOrReorderedPacketIsIgnored() {assertEquals(initial,reduce(initial,event("state",seq=4,payload=buildJsonObject {put("state","speaking")})))}
    @Test fun anotherRoomIsIgnored() {assertEquals(initial,reduce(initial,event("state").copy(session_id="other")))}
    @Test fun unknownEventCannotAdvanceTurn() {assertEquals(initial,reduce(initial,event("unknown",100)))}
    @Test fun interruptionRemovesCancelledVisualAndPartial() {
        val s=initial.copy(captions=listOf(Caption("a","tutor","old",false,3),Caption("b","student","kept",true,2)),visuals=listOf(Visual("v","formula","F","F=ma","seg",3)))
        val c=reduce(s,event("interrupt",4))
        assertEquals("interrupted",c.status);assertTrue(c.visuals.isEmpty());assertEquals(listOf("b"),c.captions.map {it.id})
    }
    @Test fun finalTranscriptReplacesPartial() {
        val partial=event("transcript",payload=buildJsonObject {put("speaker","student");put("text","Kir");put("final",false);put("segment_id","x")})
        val final=partial.copy(sequence=7,payload=buildJsonObject {put("speaker","student");put("text","Kirchhoff");put("final",true);put("segment_id","x")})
        val c=reduce(reduce(initial,partial),final)
        assertEquals(1,c.captions.size);assertEquals("Kirchhoff",c.captions.single().text);assertTrue(c.captions.single().final)
    }
    @Test fun nearestRankIncludesTailAndIgnoresInvalidValues() {
        assertNull(percentile(emptyList(),.5));assertEquals(10.0,percentile((1..20).map {it.toDouble()},.5)!!,0.0);assertEquals(19.0,percentile((1..20).map {it.toDouble()},.95)!!,0.0);assertEquals(4.0,percentile(listOf(Double.NaN,-1.0,4.0),.5)!!,0.0)
    }
    @Test fun malformedOrOversizedMessagesAreRejected() {assertNull(decodeEvent(ByteArray(16000)));assertNull(decodeEvent("bad".encodeToByteArray()));assertNull(decodeEvent(json.encodeToString(event("state").copy(schema_version=2)).encodeToByteArray()))}
    @Test fun unicodeSerializationRoundtrip() {val e=event("transcript",payload=buildJsonObject{put("text","किरचॉफ Kirchhoff");put("speaker","student")});assertEquals(e,decodeEvent(json.encodeToString(e).encodeToByteArray()))}
    @Test fun malformedPayloadCannotCrashReducer() {val e=event("telemetry",payload=buildJsonObject {put("value_ms",buildJsonObject{})});assertTrue(reduce(initial,e).metrics.isEmpty())}
    @Test fun unknownMeasurementIsNotZero() {assertTrue(initial.metrics.isEmpty());assertNull(percentile(initial.metrics.map {it.value_ms},.5))}
    @Test fun duplicateVisualUsesStableUniqueKey() {val e=event("visual",payload=buildJsonObject{put("kind","formula");put("segment_id","x")});assertEquals(1,reduce(reduce(initial,e),e.copy(sequence=7)).visuals.size)}
    @Test fun voiceLockStatesAndStatsUpdateCleanly() {
        val rec=reduce(initial,event("voicelock",payload=buildJsonObject {put("state","recalibrate")}))
        assertEquals("recalibrate",rec.voiceLockState)
        val unknown=reduce(rec,event("voicelock",seq=7,payload=buildJsonObject {put("state","bogus")}))
        assertEquals("recalibrate",unknown.voiceLockState)
        val stats=reduce(unknown,event("voice_stats",seq=8,payload=buildJsonObject {put("similarity",0.74);put("accepted_events",3);put("rejected_events",2);put("snr_db",14.2)}))
        assertEquals(3,stats.voiceStats["accepted_events"]?.jsonPrimitive?.int)
    }
}
