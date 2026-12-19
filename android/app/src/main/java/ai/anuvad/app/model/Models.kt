package ai.anuvad.app.model

import kotlinx.serialization.*
import kotlinx.serialization.json.*
import kotlin.math.ceil

@Serializable data class SessionRequest(val language: String, val subject: String, val topic: String = "", val voicelock: ai.anuvad.app.audio.VoiceProfile? = null, val level: String = "secondary")
@Serializable data class SessionToken(val session_id: String, val room_name: String, val livekit_url: String, val participant_token: String, val expires_at: Long)
@Serializable data class WireEvent(val schema_version: Int = 1, val session_id: String, val turn_id: Long, val sequence: Long, val type: String, val payload: JsonObject = buildJsonObject {})
@Serializable data class Caption(val id: String, val speaker: String, val text: String, val final: Boolean, val turn: Long)
@Serializable data class Visual(val id: String, val kind: String, val title: String, val content: String, val segment: String, val turn: Long)
@Serializable data class Metric(val name: String, val value_ms: Double, val clock: String = "server_monotonic", val turn: Long = 0)
@Serializable data class Classroom(
    val sessionId: String = "", val status: String = "idle", val turn: Long = 0, val sequence: Long = -1,
    val captions: List<Caption> = emptyList(), val visuals: List<Visual> = emptyList(),
    val metrics: List<Metric> = emptyList(), val vad: String = "Not measured", val network: String = "Not measured",
    val staleEvents: Int = 0, val error: String? = null, val muted: Boolean = false,
    val startedAt: Long = 0, val durationMs: Long = 0, val keyterms: List<String> = emptyList(),
    val subject: String = "Auto", val topic: String = "", val contextSource: String = "",
    val voiceLockState: String = "off", val voiceStats: JsonObject = buildJsonObject {}
)

val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }
fun percentile(values: List<Double>, p: Double): Double? {
    require(p in 0.0..1.0)
    val sorted = values.filter { it.isFinite() && it >= 0 }.sorted()
    return sorted.getOrNull((ceil(p * sorted.size).toInt() - 1).coerceAtLeast(0))
}
fun decodeEvent(bytes: ByteArray): WireEvent? = if (bytes.size > 15000) null else runCatching {
    json.decodeFromString<WireEvent>(bytes.decodeToString()).takeIf { it.schema_version == 1 && it.sequence >= 0 && it.turn_id >= 0 }
}.getOrNull()
private fun JsonObject.s(key: String) = (this[key] as? JsonPrimitive)?.contentOrNull.orEmpty()
fun reduce(s: Classroom, e: WireEvent): Classroom {
    if (e.session_id != s.sessionId || e.sequence <= s.sequence) return s
    if (e.turn_id < s.turn) return s.copy(staleEvents = s.staleEvents + 1, sequence = e.sequence)
    val next = s.copy(sequence = e.sequence, turn = e.turn_id)
    val p = e.payload
    return when(e.type) {
        "state" -> next.copy(status = p.s("state").takeIf { it in setOf("listening","thinking","speaking","interrupted","reconnecting","disconnected","error") } ?: s.status)
        "interrupt" -> next.copy(status = "interrupted", captions = s.captions.filter { it.final || it.turn >= e.turn_id }, visuals = s.visuals.filter { it.turn >= e.turn_id })
        "transcript" -> {
            val text = p.s("text").take(8000)
            val id = "${e.turn_id}:${p.s("speaker")}:${p.s("segment_id")}"
            val caption = Caption(id, p.s("speaker"), text, (p["final"] as? JsonPrimitive)?.booleanOrNull ?: false, e.turn_id)
            if (caption.speaker !in setOf("student", "tutor")) next else next.copy(captions = (s.captions.filterNot { it.id == id } + caption).takeLast(200))
        }
        "visual" -> {
            val kind = p.s("kind")
            val id = "${e.turn_id}:${p.s("segment_id")}"
            if (kind !in setOf("formula","code","definition","diagram")) next else next.copy(visuals = (s.visuals.filterNot { it.id == id } + Visual(id, kind, p.s("title").take(120), p.s("content").take(5000), p.s("segment_id"), e.turn_id)).takeLast(30))
        }
        "telemetry" -> {
            val value = (p["value_ms"] as? JsonPrimitive)?.doubleOrNull
            if (value == null || !value.isFinite() || value < 0) next else next.copy(metrics = (s.metrics + Metric(p.s("name"), value, p.s("clock"), e.turn_id)).takeLast(1000))
        }
        "vad" -> next.copy(vad = p.s("state"))
        "voicelock" -> next.copy(voiceLockState=p.s("state").takeIf {it in setOf("off","active","listening","filtered","unclear","recalibrate")} ?: s.voiceLockState)
        "voice_stats" -> next.copy(voiceStats=p)
        "playback" -> next
        "context" -> if(p.s("subject") in setOf("Auto","Maths","Physics","Chemistry","Computer Science"))next.copy(subject=p.s("subject"),topic=p.s("topic").take(160),contextSource=p.s("source").take(40)) else s
        "keyterms" -> next.copy(keyterms = (p["terms"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }?.take(50) ?: emptyList())
        "error" -> next.copy(status = "error", error = p.s("message").take(400))
        else -> s // Unknown events must not advance a turn or sequence.
    }
}
