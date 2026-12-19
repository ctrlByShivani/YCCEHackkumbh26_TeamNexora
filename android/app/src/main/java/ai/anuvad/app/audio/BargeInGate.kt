package ai.anuvad.app.audio

import ai.anuvad.app.model.WireEvent
import kotlinx.serialization.json.*

/** Local reversible mute is independent of server speaker verification latency.
 * Only a confirmed interrupt advances the generation fence. */
class BargeInGate {
    var turn=0L; private set
    private var sequence=-1L
    private var fence=0L
    private var confirmed=false
    private var provisionalTurn=-1L
    private var expires=0L
    val muted get()=confirmed || expires>0
    fun candidate(now:Long){if(!confirmed){provisionalTurn=turn;expires=now+1200}}
    fun manual(){confirmed=true;expires=0;fence=turn+1}
    fun disconnected(){confirmed=true;expires=0;fence=turn}
    fun tick(now:Long){if(expires>0 && now>=expires)expires=0}
    fun reset(){turn=0;sequence=-1;fence=0;confirmed=false;expires=0;provisionalTurn=-1}
    fun receive(event:WireEvent,now:Long):Boolean {
        if(event.sequence<=sequence || event.turn_id<turn)return false
        sequence=event.sequence;turn=event.turn_id
        when(event.type){
            "interrupt"->{confirmed=true;expires=0;fence=maxOf(fence,turn)}
            "playback"->when(event.payload["action"]?.jsonPrimitive?.contentOrNull){
                "duck"->candidate(now)
                "resume"->expires=0
            }
            "state"->if(event.payload["state"]?.jsonPrimitive?.contentOrNull=="speaking" && turn>=fence && (expires==0L || turn>provisionalTurn)){
                confirmed=false;expires=0
            }
        }
        return true
    }
}
