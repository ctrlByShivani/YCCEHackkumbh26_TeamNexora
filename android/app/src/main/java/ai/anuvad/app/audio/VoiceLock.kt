package ai.anuvad.app.audio

import ai.anuvad.app.data.Auth
import ai.anuvad.app.data.Backend
import ai.anuvad.app.model.json
import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.MicrophoneDirection
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import kotlinx.coroutines.*
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.*
import okhttp3.*
import okio.ByteString.Companion.toByteString
import java.io.File
import java.security.KeyStore
import java.util.concurrent.TimeUnit
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

@Serializable data class VoiceProfile(
    val model: String, val embedding: List<Float>, val speaker_embedding: List<Float>,
    val threshold: Float, val calibration_min_similarity: Float = 0f,
    val mode: String = "balanced", val sensitivity: Float = 0f,
    val session_consent: Boolean = true,
    val consented_backend: String = ""
)

/** App-private, excluded from backup, AES-GCM key lives in Android Keystore.
 * Neither embeddings nor enrollment audio are exposed to Compose or telemetry. */
class VoiceProfileStore(context: Context) {
    private val file=File(context.noBackupFilesDir,"voicelock.enc")
    private val alias="anuvad.voicelock.v1"
    private fun key(): SecretKey {
        val store=KeyStore.getInstance("AndroidKeyStore").apply {load(null)}
        (store.getKey(alias,null) as? SecretKey)?.let {return it}
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(alias,KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        }.generateKey()
    }
    fun load(): VoiceProfile? {
        if(!file.exists())return null
        return runCatching {
            val bytes=file.readBytes()
            val cipher=Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE,key(),GCMParameterSpec(128,bytes.copyOfRange(0,12)))
            val clear=cipher.doFinal(bytes.copyOfRange(12,bytes.size))
            try {json.decodeFromString<VoiceProfile>(clear.decodeToString())} finally {clear.fill(0)}
        }.getOrNull()
    }
    fun save(profile: VoiceProfile) {
        val cipher=Cipher.getInstance("AES/GCM/NoPadding").apply {init(Cipher.ENCRYPT_MODE,key())}
        val clear=json.encodeToString(profile).encodeToByteArray()
        try {
            val next=File(file.parentFile,"voicelock.tmp")
            next.writeBytes(cipher.iv+cipher.doFinal(clear))
            check(next.renameTo(file)) {"Could not store the encrypted voice profile."}
        } finally {clear.fill(0)}
    }
    fun delete() {
        file.delete();File(file.parentFile,"voicelock.tmp").delete()
        KeyStore.getInstance("AndroidKeyStore").apply {load(null);if(containsAlias(alias))deleteEntry(alias)}
    }
}

/** Optional foreground-only enrollment. 20ms frames streamed to the configured
 * backend with informed consent; no enrollment file is created anywhere. */
class VoiceCalibration(private val auth: Auth) {
    private val client=OkHttpClient.Builder().readTimeout(25,TimeUnit.SECONDS).build()
    @SuppressLint("MissingPermission")
    suspend fun capture(base: String, progress: (Int)->Unit): VoiceProfile = withContext(Dispatchers.IO) {
        val endpoint=Backend(auth).validateBase(base).replaceFirst("https://","wss://").replaceFirst("http://","ws://")+"/v1/voicelock/enroll"
        val ready=CompletableDeferred<Unit>();val result=CompletableDeferred<VoiceProfile>()
        val token=auth.token()
        val socket=client.newWebSocket(Request.Builder().url(endpoint).header("Authorization","Bearer $token").build(),object: WebSocketListener() {
            override fun onOpen(ws: WebSocket,response: Response) {
                ws.send("{\"consent\":true,\"adult_or_guardian\":true,\"format\":\"pcm16-16000-mono\"}")
            }
            override fun onMessage(ws: WebSocket,text: String) {
                runCatching {
                    val message=json.parseToJsonElement(text).jsonObject
                    when(message["state"]?.jsonPrimitive?.content) {
                        "ready" -> ready.complete(Unit)
                        "complete" -> result.complete(json.decodeFromJsonElement<VoiceProfile>(message.getValue("profile")))
                        "error" -> {
                            val failure=java.io.IOException(message["message"]?.jsonPrimitive?.content ?: "Voice calibration failed.")
                            ready.completeExceptionally(failure);result.completeExceptionally(failure)
                        }
                    }
                }.onFailure {ready.completeExceptionally(it);result.completeExceptionally(it)}
            }
            override fun onFailure(ws: WebSocket,t: Throwable,response: Response?) {
                val failure=java.io.IOException("Calibration connection failed. Check your sign-in and local backend.")
                ready.completeExceptionally(failure);result.completeExceptionally(failure)
            }
            override fun onClosed(ws: WebSocket,code: Int,reason: String) {
                if(!result.isCompleted)result.completeExceptionally(java.io.IOException("Calibration disconnected. Please retry."))
            }
        })
        var recorder: AudioRecord?=null
        val bytes=ByteArray(640)
        try {
            withTimeout(15000){ready.await()}
            val buffer=maxOf(AudioRecord.getMinBufferSize(16000,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT),640*8)
            recorder=AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION,16000,AudioFormat.CHANNEL_IN_MONO,AudioFormat.ENCODING_PCM_16BIT,buffer)
            check(recorder.state==AudioRecord.STATE_INITIALIZED){"Microphone could not start."}
            if(Build.VERSION.SDK_INT>=Build.VERSION_CODES.Q) {
                runCatching { recorder.setPreferredMicrophoneDirection(MicrophoneDirection.MIC_DIRECTION_TOWARDS_USER) }
            }
            recorder.startRecording()
            for(frame in 0 until 400) {
                currentCoroutineContext().ensureActive()
                var offset=0
                while(offset<bytes.size) {
                    val count=recorder.read(bytes,offset,bytes.size-offset,AudioRecord.READ_BLOCKING)
                    check(count>0){"Microphone capture failed."};offset+=count
                }
                check(socket.queueSize()<640*25 && socket.send(bytes.toByteString())) {"Calibration network is too slow. Please retry."}
                if(frame%10==0)progress(frame*100/400)
            }
            recorder.stop();recorder.release();recorder=null
            progress(100)
            check(socket.send("finish")) {"Calibration connection closed."}
            withTimeout(15000){result.await()}.copy(consented_backend=Backend(auth).validateBase(base))
        } finally {
            runCatching {recorder?.stop()};recorder?.release();bytes.fill(0)
            socket.cancel();ready.cancel();result.cancel()
        }
    }
}
