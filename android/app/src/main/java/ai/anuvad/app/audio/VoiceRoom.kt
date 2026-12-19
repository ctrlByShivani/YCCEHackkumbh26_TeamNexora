package ai.anuvad.app.audio

import ai.anuvad.app.model.*
import android.content.Context
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.os.Build
import android.os.SystemClock
import io.livekit.android.AudioOptions
import io.livekit.android.LiveKit
import io.livekit.android.LiveKitOverrides
import io.livekit.android.audio.AudioSwitchHandler
import io.livekit.android.events.RoomEvent
import io.livekit.android.events.collect
import io.livekit.android.room.Room
import io.livekit.android.room.track.LocalAudioTrackOptions
import io.livekit.android.room.track.RemoteAudioTrack
import io.livekit.android.room.track.LocalAudioTrack
import livekit.org.webrtc.AudioTrackSink
import java.nio.ByteBuffer
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.*

/** One owner per session. Bounded post-AEC/reference PCM is inspected off audio callbacks;
 * only audio levels and protocol events reach Compose. No recordings are persisted. */
class VoiceRoom(private val context: Context, private val parent: CoroutineScope) {
    private var room: Room? = null
    private var sessionScope: CoroutineScope? = null
    private var localSpeechMs = 0
    private var interruptSent = false
    private var suppressed = false
    private var provisionalDucked = false
    private var sequence = 0L
    private var id = ""
    private var currentTurn = 0L
    private var minResumeTurn = 0L
    private var locked = false
    private var tutorSpeaking=false
    private val playbackGate=BargeInGate()
    private val echoEvidence=EchoEvidence()
    private var localCapture:LocalAudioTrack?=null
    private val remoteCaptures=mutableSetOf<RemoteAudioTrack>()
    private var echoLevelBaseline=.005f
    private var echoBaselineLearned=false
    private var candidateStarted=0L
    private var candidateId=0L
    private var continuingSpeechMs=0
    private var continuationSent=false
    private var microphoneNoiseFloor=.0001f
    private data class PcmSample(val bytes:ByteArray,val bits:Int,val rate:Int,val channels:Int,val frames:Int,val playback:Boolean)
    @Volatile private var echoSamples:Channel<PcmSample>?=null
    private fun inspectPcm(data:ByteBuffer,bits:Int,rate:Int,channels:Int,frames:Int,playback:Boolean){
        val samples=echoSamples?:return
        if(bits!=16 || frames<=0 || channels !in 1..2)return
        val count=minOf(data.remaining(),frames*channels*2)
        if(count<=0 || count>19200)return
        val copy=ByteArray(count);data.asReadOnlyBuffer().get(copy)
        val packet=PcmSample(copy,bits,rate,channels,frames,playback)
        if(samples.trySend(packet).isFailure)copy.fill(0)
    }
    private val micSink=object:AudioTrackSink {
        override fun onData(data:ByteBuffer,bits:Int,rate:Int,channels:Int,frames:Int,timestamp:Long){inspectPcm(data,bits,rate,channels,frames,false)}
    }
    private val playbackSink=object:AudioTrackSink {
        override fun onData(data:ByteBuffer,bits:Int,rate:Int,channels:Int,frames:Int,timestamp:Long){inspectPcm(data,bits,rate,channels,frames,true)}
    }
    private var preferredDeviceName: String? = null
    val levels = MutableStateFlow(0f to 0f)
    var onEvent: (WireEvent) -> Unit = {}
    var onConnection: (String) -> Unit = {}
    var onNetwork: (String) -> Unit = {}
    var onFailure: (String) -> Unit = {}

    suspend fun connect(token: SessionToken, speaker: Boolean, voiceLock: Boolean = false, noiseMode: String = "standard") {
        disconnect()
        id = token.session_id
        sequence = 0
        currentTurn = 0
        minResumeTurn = 0
        locked = voiceLock
        tutorSpeaking=false
        playbackGate.reset()
        val r = LiveKit.create(
            context,
            options = RoomOptionsWithOptions(noiseMode),
            overrides = LiveKitOverrides(
                audioOptions = AudioOptions(
                    javaAudioDeviceModuleCustomizer = { builder ->
                        builder.setUseHardwareNoiseSuppressor(false)
                        builder.setUseHardwareAcousticEchoCanceler(false)
                    },
                ),
            ),
        )
        room = r
        (r.audioHandler as? AudioSwitchHandler)?.apply {
            audioMode = AudioManager.MODE_IN_COMMUNICATION
            onAudioFocusChangeListener = AudioManager.OnAudioFocusChangeListener { focus ->
                if (focus < 0) parent.launch { disconnect(); onFailure("Audio focus lost. The microphone has been released.") }
            }
        }
        val scope = CoroutineScope(parent.coroutineContext + SupervisorJob(parent.coroutineContext[Job]))
        sessionScope = scope
        val samples=Channel<PcmSample>(24,BufferOverflow.DROP_OLDEST,onUndeliveredElement={it.bytes.fill(0)})
        echoSamples=samples
        scope.launch(Dispatchers.Default.limitedParallelism(1)){
            try{for(sample in samples){
                try{echoEvidence.feed(ByteBuffer.wrap(sample.bytes),sample.bits,sample.rate,sample.channels,sample.frames,sample.playback)}
                finally{sample.bytes.fill(0)}
            }}finally{echoEvidence.reset()}
        }
        scope.launch {
            r.events.collect { e ->
                when (e) {
                    is RoomEvent.Connected -> onConnection("listening")
                    is RoomEvent.Reconnecting -> { suppress(); onConnection("reconnecting") }
                    is RoomEvent.Reconnected -> { send("sync"); onConnection("listening") }
                    is RoomEvent.Disconnected -> { onConnection("disconnected"); disconnect() }
                    is RoomEvent.FailedToConnect -> onFailure("Could not connect to the voice room. Check network and LiveKit configuration.")
                    is RoomEvent.ParticipantDisconnected -> if (e.participant.identity?.value == "tutor-$id") {
                        disconnect()
                        onFailure("Voice tutor disconnected. Start a new classroom to reconnect.")
                    }
                    is RoomEvent.ConnectionQualityChanged -> onNetwork(e.quality.name)
                    is RoomEvent.TrackSubscribed -> (e.track as? RemoteAudioTrack)?.let {track->
                        if(remoteCaptures.add(track))track.addSink(playbackSink)
                        if(suppressed || provisionalDucked)track.setVolume(0.0)
                    }
                    is RoomEvent.DataReceived -> if (e.topic == "anuvad.events" && e.participant?.identity?.value == "tutor-$id") {
                        val event = decodeEvent(e.data)
                        if (event != null && event.session_id == id) {
                            val fresh=playbackGate.receive(event,SystemClock.elapsedRealtime())
                            if (fresh && event.turn_id >= currentTurn) {
                                if(event.type=="state")tutorSpeaking=(event.payload["state"] as? JsonPrimitive)?.content=="speaking"
                                currentTurn = event.turn_id
                                if (event.type == "interrupt") {
                                    provisionalDucked = false
                                    minResumeTurn = maxOf(minResumeTurn, event.turn_id)
                                    suppress()
                                }
                                if (event.type == "playback") {
                                    when ((event.payload["action"] as? JsonPrimitive)?.content) {
                                        "duck" -> {
                                            provisionalDucked = true
                                        }
                                        "resume" -> {
                                            provisionalDucked = false
                                        }
                                    }
                                }
                                // Agent clears its source queue before this fence. Audio playout is
                                // unblocked only for a fresh turn, never on transcript packets.
                                if (event.type == "state" && (event.payload["state"] as? JsonPrimitive)?.content == "speaking" && event.turn_id >= minResumeTurn) {
                                    provisionalDucked = false
                                    resume()
                                }
                            }
                            applyPlaybackGate()
                            onEvent(event)
                        }
                    }
                    else -> Unit
                }
            }
        }
        try {
            withTimeout(20000) {
                r.connect(token.livekit_url, token.participant_token)
                r.localParticipant.setMicrophoneEnabled(true)
                localCapture=r.localParticipant.getOrCreateDefaultAudioTrack().also {it.addSink(micSink)}
            }
            send("sync")
            val explicit = preferredDeviceName
            if (explicit != null && devices().contains(explicit)) selectRoute(explicit) else route(speaker)
            scope.launch {
                while (isActive) {
                    val local = r.localParticipant.audioLevel.coerceIn(0f, 1f)
                    val remote = r.remoteParticipants.values.maxOfOrNull { it.audioLevel } ?: 0f
                    levels.value = local to if (suppressed || provisionalDucked) 0f else remote
                    val speaking = r.localParticipant.isSpeaking
                    val now=SystemClock.elapsedRealtime()
                    if(!speaking && !tutorSpeaking)microphoneNoiseFloor=.95f*microphoneNoiseFloor+.05f*echoEvidence.microphoneRms
                    if(tutorSpeaking && echoEvidence.likelyEcho && !playbackGate.muted){
                        if(!echoBaselineLearned){echoLevelBaseline=maxOf(.005f,local);echoBaselineLearned=true}
                        else if(local<echoLevelBaseline*1.5f)echoLevelBaseline=.95f*echoLevelBaseline+.05f*local
                    }
                    val probableStudent=!echoEvidence.likelyEcho || local>maxOf(.025f,echoLevelBaseline*1.8f)
                    localSpeechMs = if (speaking && local > 0.015f && probableStudent) localSpeechMs + 50 else 0
                    if (!speaking) interruptSent = false
                    if (localSpeechMs >= 100 && !interruptSent && (tutorSpeaking || remote > 0.01f)) {
                        playbackGate.candidate(SystemClock.elapsedRealtime())
                        applyPlaybackGate() // reversible cutoff; server confirms independent speech
                        candidateId++;candidateStarted=now;continuingSpeechMs=0;continuationSent=false
                        send("barge_candidate",buildJsonObject {put("candidate_id",candidateId)})
                        interruptSent = true
                    }
                    // Clear the 160 ms microphone window and acoustic tail
                    // before checking continued speech after playback is muted.
                    if(candidateStarted>0 && playbackGate.muted && now-candidateStarted>=350 && !continuationSent){
                        val independent=speaking && local>.005f && echoEvidence.microphoneRms>maxOf(.00015f,microphoneNoiseFloor*2f) && !echoEvidence.likelyEcho
                        continuingSpeechMs=if(independent)continuingSpeechMs+50 else 0
                        if(continuingSpeechMs>=100){
                            continuationSent=true
                            send("barge_confirmed",buildJsonObject {put("candidate_id",candidateId);put("after_local_mute",true)})
                        }
                    }
                    if(!playbackGate.muted)candidateStarted=0
                    val wasMuted=playbackGate.muted
                    playbackGate.tick(SystemClock.elapsedRealtime())
                    if(wasMuted!=playbackGate.muted)applyPlaybackGate()
                    delay(50)
                }
            }
        } catch (e: Exception) {
            disconnect()
            throw e
        }
    }

    private fun RoomOptionsWithOptions(noiseMode: String) = io.livekit.android.RoomOptions(
        audioTrackCaptureDefaults = LocalAudioTrackOptions(
            noiseSuppression = noiseMode != "off",
            echoCancellation = true,
            autoGainControl = true,
            highPassFilter = true,
            typingNoiseDetection = true,
        ),
    )

    private fun remoteAudio() =
        room?.remoteParticipants?.values?.flatMap { it.trackPublications.values }?.mapNotNull { it.track as? RemoteAudioTrack }.orEmpty()

    private fun suppress() {
        playbackGate.disconnected()
        suppressed = true
        remoteAudio().forEach { it.setVolume(0.0) }
    }

    private fun resume() {
        applyPlaybackGate()
    }
    private fun applyPlaybackGate(){
        suppressed=playbackGate.muted;provisionalDucked=false
        remoteAudio().forEach {it.setVolume(if(playbackGate.muted)0.0 else 1.0)}
    }
    suspend fun interruptManually(){playbackGate.manual();applyPlaybackGate();send("interrupt",buildJsonObject {put("manual",true)})}

    suspend fun mute(value: Boolean) {
        room?.localParticipant?.setMicrophoneEnabled(!value)
        send("mute", buildJsonObject { put("muted", value) })
    }

    fun devices(): List<String> {
        val active = (room?.audioHandler as? AudioSwitchHandler)?.availableAudioDevices?.map { it.name }.orEmpty()
        if (active.isNotEmpty()) return active
        val manager = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return emptyList()
        val seen = linkedSetOf<String>()
        for (dev in manager.getDevices(AudioManager.GET_DEVICES_OUTPUTS)) {
            val label = when (dev.type) {
                AudioDeviceInfo.TYPE_BLUETOOTH_SCO, AudioDeviceInfo.TYPE_BLUETOOTH_A2DP, AudioDeviceInfo.TYPE_BLE_HEADSET ->
                    dev.productName?.toString()?.takeIf { it.isNotBlank() } ?: "Bluetooth"
                AudioDeviceInfo.TYPE_WIRED_HEADSET, AudioDeviceInfo.TYPE_WIRED_HEADPHONES, AudioDeviceInfo.TYPE_USB_HEADSET ->
                    "Wired Headset"
                AudioDeviceInfo.TYPE_BUILTIN_SPEAKER -> "Speakerphone"
                AudioDeviceInfo.TYPE_BUILTIN_EARPIECE -> "Earpiece"
                else -> null
            }
            if (label != null) seen.add(label)
        }
        return seen.toList()
    }

    fun refreshRouting() {
        (room?.audioHandler as? AudioSwitchHandler)?.let { it.stop(); it.start() }
    }

    fun selectRoute(name: String) {
        preferredDeviceName = name
        (room?.audioHandler as? AudioSwitchHandler)?.let { handler ->
            val match = handler.availableAudioDevices.firstOrNull {
                it.name == name || it.name.contains(name, ignoreCase = true)
            }
            handler.selectDevice(match)
        }
    }

    fun route(speaker: Boolean) {
        preferredDeviceName = null
        (room?.audioHandler as? AudioSwitchHandler)?.let { handler ->
            val external = handler.availableAudioDevices.firstOrNull {
                val cls = it.javaClass.simpleName
                cls.contains("Bluetooth", ignoreCase = true) || cls.contains("Wired", ignoreCase = true)
            }
            val device = external ?: handler.availableAudioDevices.firstOrNull {
                it.javaClass.simpleName == if (speaker) "Speakerphone" else "Earpiece"
            }
            handler.selectDevice(device)
        }
    }

    suspend fun send(type: String, payload: JsonObject = buildJsonObject {}) {
        room?.localParticipant?.publishData(
            json.encodeToString(
                WireEvent(session_id = id, turn_id = currentTurn, sequence = ++sequence, type = type, payload = payload),
            ).encodeToByteArray(),
            topic = "anuvad.control",
        )?.getOrThrow()
    }

    fun disconnect() {
        echoSamples?.cancel();echoSamples=null
        sessionScope?.cancel()
        sessionScope = null
        runCatching {localCapture?.removeSink(micSink)};localCapture=null
        remoteCaptures.forEach {track->runCatching {track.removeSink(playbackSink)}};remoteCaptures.clear()
        echoEvidence.reset();echoLevelBaseline=.005f;echoBaselineLearned=false
        room?.disconnect()
        room?.release()
        room = null
        localSpeechMs = 0
        interruptSent = false
        candidateStarted=0;candidateId=0;continuingSpeechMs=0;continuationSent=false;microphoneNoiseFloor=.0001f
        suppressed = false
        provisionalDucked = false
        levels.value = 0f to 0f
    }
}
