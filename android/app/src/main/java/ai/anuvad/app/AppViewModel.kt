package ai.anuvad.app

import android.app.Application
import android.content.Context
import android.os.SystemClock
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import androidx.room.Room
import ai.anuvad.app.audio.VoiceRoom
import ai.anuvad.app.audio.VoiceProfileStore
import ai.anuvad.app.audio.VoiceCalibration
import ai.anuvad.app.data.*
import ai.anuvad.app.model.*
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.*
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.*
import java.util.UUID

data class AppState(val prefs: Preferences = Preferences(), val loaded: Boolean = false, val signedIn: Boolean = false, val busy: Boolean = false, val error: String? = null, val health: String = "Not checked", val history: List<SavedSession> = emptyList(), val classroom: Classroom = Classroom(), val summary: SavedSession? = null, val evaluation: String = "", val evaluationBusy: Boolean = false, val voiceProfileReady: Boolean = false, val calibrating: Boolean = false, val calibrationProgress: Int = 0, val calibrationMessage: String = "")
class AppViewModel(application: Application) : AndroidViewModel(application) {
    val auth = Auth(application)
    private val api = Backend(auth)
    private val preferences = PreferenceStore(application)
    private val profiles=VoiceProfileStore(application)
    private var calibrationJob: Job?=null
    private val database = Room.databaseBuilder(application, HistoryDatabase::class.java, "history.db").build()
    private val dao = database.sessions()
    private val _state = MutableStateFlow(AppState(signedIn = auth.signedIn))
    val state: StateFlow<AppState> = _state.asStateFlow()
    val voice = VoiceRoom(application, viewModelScope)
    val levels = voice.levels.asStateFlow()
    private var connectionJob: Job? = null
    private var durationJob: Job? = null
    private var evalJob: Job? = null
    private var request = SessionRequest("mr-IN", "Auto")
    init {
        viewModelScope.launch(Dispatchers.IO) {_state.update {it.copy(voiceProfileReady=profiles.load()!=null)}}
        viewModelScope.launch { preferences.state.collect { p -> _state.update { it.copy(prefs=p, loaded=true) } } }
        viewModelScope.launch { dao.observe().collect { sessions -> _state.update { it.copy(history=sessions) } } }
        voice.onEvent = { e -> _state.update { it.copy(classroom = reduce(it.classroom,e)) } }
        voice.onConnection = { status -> _state.update { it.copy(classroom=it.classroom.copy(status=status)) } }
        voice.onNetwork = { quality -> _state.update { it.copy(classroom=it.classroom.copy(network=quality)) } }
        voice.onFailure = { message -> _state.update { it.copy(classroom=it.classroom.copy(status="error",error=message)) } }
    }
    fun pref(key: String, value: String) = viewModelScope.launch { preferences.set(key, value) }
    fun pref(key: String, value: Boolean) = viewModelScope.launch { preferences.set(key, value) }
    fun clearError() { _state.update { it.copy(error=null) } }
    fun error(message: String) { _state.update { it.copy(error=message) } }
    fun signIn(context: Context) = viewModelScope.launch {
        _state.update { it.copy(busy=true,error=null) }
        try { auth.signIn(context); _state.update { it.copy(signedIn=true) } }
        catch(e: androidx.credentials.exceptions.GetCredentialCancellationException) { }
        catch(e: androidx.credentials.exceptions.NoCredentialException) {
            val config=android.content.res.Configuration(getApplication<Application>().resources.configuration).apply {setLocale(java.util.Locale.forLanguageTag(state.value.prefs.language))}
            error(getApplication<Application>().createConfigurationContext(config).getString(R.string.google_account_missing))
        }
        catch(e: Exception) { error(e.message ?: "Google sign-in failed. Check your connection.") }
        finally { _state.update { it.copy(busy=false) } }
    }
    fun signOut(context: Context) = viewModelScope.launch {
        end(false)
        cancelCalibration()
        withContext(Dispatchers.IO){profiles.delete()}
        preferences.set("voicelock",false)
        _state.update {it.copy(voiceProfileReady=false,calibrationMessage="")}
        try { auth.signOut(context) } catch(e: Exception) { error("Account signed out. Could not clear the device credential selection.") }
        _state.update { it.copy(signedIn=false,summary=null,evaluation="") }
        dao.clear() // Explicit sign-out confirmation explains deletion.
        java.io.File(context.cacheDir,"exports").listFiles()?.forEach { it.delete() }
    }
    fun checkHealth() = viewModelScope.launch {
        _state.update { it.copy(health="Checking…") }
        try {
            val r = json.parseToJsonElement(api.call(state.value.prefs.backend,"/health",secure=false)).jsonObject
            val ready = r["ready"]?.jsonPrimitive?.booleanOrNull == true
            _state.update { it.copy(health=if(ready) "Ready" else "Setup required") }
        } catch(e: Exception) { _state.update { it.copy(health=e.message ?: "Backend unreachable") } }
    }
    fun start(subject: String, topic: String) {
        if (connectionJob?.isActive == true || state.value.classroom.sessionId.isNotEmpty()) return
        request = SessionRequest(state.value.prefs.language, subject, topic.trim().take(200))
        _state.update { it.copy(classroom=Classroom(status="connecting"),summary=null) }
        connectionJob = viewModelScope.launch {
            var token: SessionToken? = null
            try {
                val p=state.value.prefs
                val enabled=p.voiceLock && p.isolationMode!="open"
                val profile=if(enabled)withContext(Dispatchers.IO){profiles.load()} else null
                check(!enabled || profile!=null){"VoiceLock profile is unavailable. Recalibrate or disable VoiceLock in Settings."}
                check(profile==null || profile.consented_backend==api.validateBase(p.backend)) {"The backend has changed. Recalibrate with consent before sending your voice profile to the new backend."}
                request=request.copy(voicelock=profile?.copy(mode=p.isolationMode,sensitivity=p.sensitivity.toFloatOrNull()?.coerceIn(-.12f,.12f) ?: 0f),level=p.level)
                token = api.create(state.value.prefs.backend,request)
                request=request.copy(voicelock=null)
                check(token.livekit_url.startsWith("wss://")) { "Backend returned an insecure LiveKit endpoint." }
                val start = SystemClock.elapsedRealtime()
                _state.update { it.copy(classroom=Classroom(sessionId=token.session_id,status="connecting",startedAt=start)) }
                voice.connect(token,state.value.prefs.speaker,enabled,p.noiseMode)
                durationJob = launch { while(isActive) { _state.update { it.copy(classroom=it.classroom.copy(durationMs=SystemClock.elapsedRealtime()-start)) }; delay(1000) } }
            } catch(e: CancellationException) { throw e }
            catch(e: Exception) {
                voice.disconnect()
                _state.update { it.copy(classroom=it.classroom.copy(status="error", error=e.message ?: "Could not start the session.")) }
                token?.let { t -> runCatching { api.call(state.value.prefs.backend,"/v1/sessions/${t.session_id}/end","{}") } }
            }
        }
    }
    fun mute() = viewModelScope.launch {
        val muted = !state.value.classroom.muted
        try { voice.mute(muted); _state.update { it.copy(classroom=it.classroom.copy(muted=muted)) } }
        catch(e: Exception) { error("Could not change the microphone. End and reconnect.") }
    }
    fun interruptTutor()=viewModelScope.launch {
        try{voice.interruptManually()}catch(e:Exception){error("Could not interrupt. End and reconnect the classroom.")}
    }
    fun keyterms(topic: String) = viewModelScope.launch {
        voice.send("keyterms",buildJsonObject { put("topic",topic.take(200)); put("subject",request.subject) })
    }
    fun end(showSummary: Boolean = true) {
        connectionJob?.cancel(); durationJob?.cancel()
        voice.disconnect() // Release locally first, even when the control server is unavailable.
        val s = state.value.classroom
        val summary = if(s.sessionId.isNotBlank()) SavedSession(s.sessionId,s.topic.ifBlank {request.topic.ifBlank {s.subject}},s.subject,request.language,System.currentTimeMillis(),if(s.startedAt > 0) SystemClock.elapsedRealtime()-s.startedAt else 0,json.encodeToString(s.captions),json.encodeToString(s.metrics)) else null
        _state.update { it.copy(classroom=Classroom(),summary=if(showSummary) summary else null) }
        viewModelScope.launch {
            if(summary != null && state.value.prefs.saveHistory) dao.save(summary)
            if(s.sessionId.isNotBlank()) runCatching { api.call(state.value.prefs.backend,"/v1/sessions/${s.sessionId}/end","{}") }.onFailure { error("Microphone released. The server could not confirm session closure; its time limit will close the room.") }
        }
    }
    fun background() { cancelCalibration();if (connectionJob?.isActive == true || state.value.classroom.sessionId.isNotBlank()) end() }
    fun enableVoiceLock(enabled: Boolean) {
        if(enabled && !state.value.voiceProfileReady){error("Calibrate your voice with consent first.");return}
        if(state.value.classroom.sessionId.isNotBlank())end(false)
        pref("voicelock",enabled)
    }
    fun calibrateVoice() {
        if(calibrationJob?.isActive==true)return
        end(false)
        calibrationJob=viewModelScope.launch {
            _state.update {it.copy(calibrating=true,calibrationProgress=0,calibrationMessage="")}
            try {
                val profile=VoiceCalibration(auth).capture(state.value.prefs.backend) {p->_state.update {it.copy(calibrationProgress=p)}}
                withContext(Dispatchers.IO){profiles.save(profile)}
                preferences.set("voicelock",true)
                _state.update {it.copy(voiceProfileReady=true,calibrationMessage="saved")}
            } catch(e:CancellationException){throw e}
            catch(e:Exception){_state.update {it.copy(calibrationMessage=e.message ?: "Calibration failed. Please retry in a quiet room.")}}
            finally {_state.update {it.copy(calibrating=false)}}
        }
    }
    fun cancelCalibration(){calibrationJob?.cancel()}
    fun deleteVoiceProfile() {
        cancelCalibration();if(state.value.classroom.sessionId.isNotBlank())end(false)
        viewModelScope.launch(Dispatchers.IO){profiles.delete();preferences.set("voicelock",false);_state.update {it.copy(voiceProfileReady=false,calibrationMessage="")}}
    }
    fun delete(id: String) = viewModelScope.launch { dao.delete(id) }
    fun clearHistory() = viewModelScope.launch { dao.clear(); java.io.File(getApplication<Application>().cacheDir,"exports").listFiles()?.forEach { it.delete() } }
    fun openSaved(saved: SavedSession) { _state.update { it.copy(summary=saved) } }
    fun runEvaluation() {
        if(evalJob?.isActive == true) return
        evalJob = viewModelScope.launch {
            _state.update { it.copy(evaluationBusy=true) }
            try {
                val start = json.parseToJsonElement(api.call(state.value.prefs.backend,"/v1/evaluations","{}")).jsonObject
                val id = start["run_id"]!!.jsonPrimitive.content
                while(isActive) {
                    val result = api.call(state.value.prefs.backend,"/v1/evaluations/$id")
                    _state.update { it.copy(evaluation=result) }
                    val status = json.parseToJsonElement(result).jsonObject["status"]?.jsonPrimitive?.content
                    if(status in setOf("complete","failed","not_run")) break
                    delay(2000)
                }
            } catch(e: Exception) { error(e.message ?: "Evaluation failed.") }
            finally { _state.update { it.copy(evaluationBusy=false) } }
        }
    }
    suspend fun evaluationReport(): String {
        val id = runCatching { json.parseToJsonElement(state.value.evaluation).jsonObject["run_id"]?.jsonPrimitive?.content }.getOrNull() ?: error("Run an evaluation first.")
        return api.call(state.value.prefs.backend,"/v1/evaluations/$id/report")
    }
    override fun onCleared() { cancelCalibration();voice.disconnect(); database.close(); super.onCleared() }
}
