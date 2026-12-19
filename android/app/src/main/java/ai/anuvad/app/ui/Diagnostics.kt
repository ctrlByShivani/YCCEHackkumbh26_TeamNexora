package ai.anuvad.app.ui

import ai.anuvad.app.*
import ai.anuvad.app.R
import ai.anuvad.app.model.*
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.res.stringResource as sr
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import kotlinx.serialization.json.*

private val prettyJson = Json { prettyPrint = true }

@Composable fun Setup(s: AppState, vm: AppViewModel, back: ()->Unit) {
    var url by rememberSaveable(s.prefs.backend) {mutableStateOf(s.prefs.backend)}
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),verticalArrangement=Arrangement.spacedBy(20.dp)) {
        PageTitle(sr(R.string.connection),back)
        SoftCard(Modifier.fillMaxWidth()) {Icon(Icons.Outlined.CloudQueue,null,tint=Orange);Text(sr(R.string.setup_required),fontSize=22.sp,fontWeight=FontWeight.Medium);Body(sr(R.string.auth_setup))}
        OutlinedTextField(url,{url=it.trim()},Modifier.fillMaxWidth(),label={Text(sr(R.string.backend_url))},singleLine=true,shape=androidx.compose.foundation.shape.RoundedCornerShape(20.dp))
        PrimaryButton(sr(R.string.save),Modifier.fillMaxWidth()) {try {ai.anuvad.app.data.Backend(vm.auth).validateBase(url);vm.pref("backend",url)}catch(e:Exception){vm.error(e.message ?: "Invalid URL")}}
        OutlinedButton({vm.checkHealth()},Modifier.fillMaxWidth().heightIn(min=52.dp)) {Text(sr(R.string.check_connection))}
        Body(s.health)
        Body("Firebase client: "+if(vm.auth.configured)"Configured" else "Not configured")
        Body("Server keys stay on the backend. Add android/app/google-services.json and the Google web OAuth client ID before rebuilding. Setup instructions are included with the source.")
    }
}

@Composable fun Engineering(s: AppState, back: ()->Unit, export: (Boolean)->Unit, evaluation: ()->Unit) {
    val c=s.classroom
    val ttfa=c.metrics.filter {it.name=="audible_ttfa"}.map {it.value_ms}
    val serverTtfa=c.metrics.filter {it.name=="server_first_frame"}.map {it.value_ms}
    val nm=sr(R.string.not_measured)
    fun value(name:String)=c.metrics.lastOrNull {it.name==name}?.value_ms?.let {"%.1f ms".format(it)} ?: nm
    fun vStat(key:String)=(c.voiceStats[key] as? JsonPrimitive)
    val evalObj=remember(s.evaluation) {runCatching {json.parseToJsonElement(s.evaluation).jsonObject["results"]?.jsonObject}.getOrNull()}
    val evalRecall=evalObj?.get("summary")?.jsonObject?.get("noisy_10db_keyterms")?.jsonObject?.get("micro_recall")?.jsonPrimitive?.doubleOrNull?.let {"%.1f%%".format(it*100)} ?: nm
    val evalWer=evalObj?.get("wer")?.jsonPrimitive?.doubleOrNull?.let {"%.1f%%".format(it*100)} ?: nm
    val evalStem=evalObj?.get("stem_accuracy")?.jsonPrimitive?.doubleOrNull?.let {"%.1f%%".format(it*100)} ?: nm
    val simStr=vStat("similarity")?.doubleOrNull?.let {sim -> val th=vStat("threshold")?.doubleOrNull; if(th!=null)"%.2f (th %.2f)".format(sim,th) else "%.2f".format(sim)} ?: nm
    val snrStr=vStat("snr_db")?.doubleOrNull?.let {"%.1f dB".format(it)} ?: nm
    val accStr=vStat("accepted_events")?.intOrNull?.toString() ?: if(c.voiceLockState=="off") nm else "0"
    val rejStr=vStat("rejected_events")?.intOrNull?.toString() ?: if(c.voiceLockState=="off") nm else "0"
    val falseIntStr=vStat("false_interruptions")?.intOrNull?.toString() ?: if(c.voiceLockState=="off") nm else "0"
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),verticalArrangement=Arrangement.spacedBy(16.dp)) {
        PageTitle(sr(R.string.engineering),back)
        SoftCard(Modifier.fillMaxWidth()) {Text(sr(R.string.targets),fontWeight=FontWeight.Medium);Body("Targets: Audible TTFA p50 < 900 ms · p95 < 1500 ms · Barge-in cutoff < 300 ms · Zero stale audio · >= 95% primary acceptance · < 5% background false acceptance · >= 95% term recall & STEM accuracy");Body(sr(R.string.telemetry_note))}
        val rows=listOf(
            "Session / run" to c.sessionId.ifBlank {nm},
            "Language" to languageName(s.prefs.language),
            "VoiceLock state" to c.voiceLockState,
            "VAD state" to c.vad,
            "Network" to c.network,
            "Speaker similarity" to simStr,
            "Speaker verification latency" to value("speaker_verification"),
            "Target extraction latency" to value("target_extraction"),
            "Estimated SNR" to snrStr,
            "Accepted speech events" to accStr,
            "Rejected background speech" to rejStr,
            "Rejected provisional mutes" to falseIntStr,
            "False interruptions (labeled audio)" to nm,
            "Audible barge-in cutoff" to value("audible_cutoff"),
            "Audible TTFA p50" to (percentile(ttfa,.5)?.let {"%.1f ms".format(it)} ?: nm),
            "Audible TTFA p95" to (percentile(ttfa,.95)?.let {"%.1f ms".format(it)} ?: nm),
            "Audible samples" to if(ttfa.isEmpty()) nm else ttfa.size.toString(),
            "STT finalization" to value("stt_finalization"),
            "LLM first token" to value("llm_first_token"),
            "TTS first frame" to value("tts_first_frame"),
            "Server first frame p50 (proxy)" to (percentile(serverTtfa,.5)?.let {"%.1f ms".format(it)} ?: nm),
            "Server first frame p95 (proxy)" to (percentile(serverTtfa,.95)?.let {"%.1f ms".format(it)} ?: nm),
            "Technical term recall (eval)" to evalRecall,
            "Word error rate (eval)" to evalWer,
            "STEM answer accuracy (eval)" to evalStem,
            "Stale audio (loopback)" to nm,
            "Rejected stale data events" to if(c.sessionId.isBlank()) nm else c.staleEvents.toString(),
            "Dynamic keyterms" to if(c.sessionId.isBlank()) nm else c.keyterms.joinToString(", ").ifBlank {"None acknowledged"},
        )
        SoftCard(Modifier.fillMaxWidth()) {rows.forEach { (label,result) -> Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(12.dp)) {Text(label,Modifier.weight(1f),fontSize=13.sp);Text(result,Modifier.weight(1f),fontSize=13.sp,color=MaterialTheme.colorScheme.onSurfaceVariant)};HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant)} }
        Row(horizontalArrangement=Arrangement.spacedBy(8.dp)) {OutlinedButton({export(false)},Modifier.weight(1f)){Text(sr(R.string.export_json))};OutlinedButton({export(true)},Modifier.weight(1f)){Text(sr(R.string.export_csv))}}
        PrimaryButton(sr(R.string.evaluation),Modifier.fillMaxWidth(),icon=Icons.Outlined.Science,onClick=evaluation)
    }
}

@Composable fun Evaluation(s: AppState, vm: AppViewModel, back: ()->Unit, export: ()->Unit) {
    var confirm by remember {mutableStateOf(false)}
    val result=remember(s.evaluation) {runCatching {prettyJson.encodeToString(JsonElement.serializer(),json.parseToJsonElement(s.evaluation))}.getOrDefault("")}
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),verticalArrangement=Arrangement.spacedBy(20.dp)) {
        PageTitle(sr(R.string.evaluation),back)
        SoftCard(Modifier.fillMaxWidth()) {Icon(Icons.Outlined.Science,null,tint=Orange);Text("20 utterances. 25 STEM terms.",fontSize=22.sp,fontWeight=FontWeight.Medium);Body(sr(R.string.evaluation_body));Body("10 dB SNR · deterministic seed 20261218 · paired keyterm comparison")}
        PrimaryButton(sr(R.string.run_evaluation),Modifier.fillMaxWidth(),enabled=!s.evaluationBusy,icon=Icons.Outlined.PlayArrow){confirm=true}
        if(s.evaluationBusy)LinearProgressIndicator(Modifier.fillMaxWidth())
        if(result.isBlank())Body(sr(R.string.not_measured)) else SoftCard(Modifier.fillMaxWidth()) {Text(result,fontFamily=androidx.compose.ui.text.font.FontFamily.Monospace,fontSize=12.sp)}
        OutlinedButton(export,Modifier.fillMaxWidth(),enabled=result.isNotBlank()) {Text(sr(R.string.export_report))}
    }
    if(confirm)AlertDialog(onDismissRequest={confirm=false},title={Text(sr(R.string.run_evaluation))},text={Body(sr(R.string.evaluation_body))},confirmButton={TextButton({confirm=false;vm.runEvaluation()}){Text(sr(R.string.run_evaluation))}},dismissButton={TextButton({confirm=false}){Text(sr(R.string.cancel))}})
}
