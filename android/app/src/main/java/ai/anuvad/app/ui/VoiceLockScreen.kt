package ai.anuvad.app.ui

import ai.anuvad.app.*
import ai.anuvad.app.R
import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.Alignment
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource as sr
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.compose.foundation.selection.toggleable
import androidx.compose.ui.semantics.Role

@Composable fun VoiceLockScreen(s: AppState,vm: AppViewModel,back: ()->Unit) {
    var consent by rememberSaveable {mutableStateOf(false)}
    var adult by rememberSaveable {mutableStateOf(false)}
    var dialog by remember {mutableStateOf("")}
    var sensitivity by remember(s.prefs.sensitivity){mutableFloatStateOf(s.prefs.sensitivity.toFloatOrNull() ?: 0f)}
    val context=LocalContext.current
    val leave: ()->Unit={vm.cancelCalibration();back()}
    androidx.activity.compose.BackHandler(s.calibrating,onBack=leave)
    val permission=rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {granted->
        if(granted && consent && adult)vm.calibrateVoice() else if(!granted)vm.error(context.getString(R.string.mic_denied))
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),verticalArrangement=Arrangement.spacedBy(14.dp)) {
        PageTitle(sr(R.string.vl_title),leave)
        SoftCard(Modifier.fillMaxWidth()) {
            Icon(Icons.Outlined.RecordVoiceOver,null,tint=Orange)
            SectionTitle(sr(R.string.vl_subtitle))
            Body(sr(if(s.voiceProfileReady)R.string.vl_saved else R.string.vl_none))
        }
        SettingsRow(Icons.Outlined.GraphicEq,sr(R.string.vl_title),click={vm.enableVoiceLock(!s.prefs.voiceLock)},trailing={Switch(s.prefs.voiceLock,{vm.enableVoiceLock(it)},enabled=s.voiceProfileReady && !s.calibrating)})
        SettingsRow(Icons.Outlined.Tune,sr(when(s.prefs.isolationMode){"strict"->R.string.vl_strict;"open"->R.string.vl_open;else->R.string.vl_balanced}),click={dialog="mode"})
        Body(sr(R.string.vl_modes))
        SoftCard(Modifier.fillMaxWidth()) {
            Text(sr(R.string.vl_sensitivity))
            Slider(sensitivity,{sensitivity=it},valueRange=-.12f.. .12f,onValueChangeFinished={vm.pref("sensitivity",sensitivity.toString())})
            Body(sr(R.string.vl_sensitivity_note))
        }
        SettingsRow(Icons.Outlined.NoiseAware,sr(R.string.vl_noise),sr(if(s.prefs.noiseMode=="off")R.string.vl_noise_off else R.string.vl_noise_standard),{dialog="noise"})
        SettingsRow(Icons.Outlined.VolumeUp,sr(R.string.audio_route),sr(if(s.prefs.speaker)R.string.speaker else R.string.earpiece),{dialog="route"})
        SettingsRow(Icons.Outlined.School,sr(R.string.vl_level),sr(when(s.prefs.level){"school"->R.string.vl_school;"university"->R.string.vl_university;else->R.string.vl_secondary}),{dialog="level"})
        SoftCard(Modifier.fillMaxWidth()) {
            Body(sr(R.string.vl_privacy))
            Row(Modifier.fillMaxWidth().toggleable(consent,enabled=!s.calibrating,role=Role.Checkbox,onValueChange={consent=it}),verticalAlignment=Alignment.CenterVertically) {Checkbox(consent,null,enabled=!s.calibrating);Text(sr(R.string.vl_consent),Modifier.weight(1f))}
            Row(Modifier.fillMaxWidth().toggleable(adult,enabled=!s.calibrating,role=Role.Checkbox,onValueChange={adult=it}),verticalAlignment=Alignment.CenterVertically) {Checkbox(adult,null,enabled=!s.calibrating);Text(sr(R.string.vl_guardian),Modifier.weight(1f))}
            Body(sr(R.string.vl_instructions))
            if(s.calibrating) {
                LinearProgressIndicator(progress={s.calibrationProgress/100f},modifier=Modifier.fillMaxWidth())
                Text("${s.calibrationProgress}%")
                TextButton({vm.cancelCalibration()}){Text(sr(R.string.cancel))}
            } else PrimaryButton(sr(if(s.voiceProfileReady)R.string.vl_recalibrate else R.string.vl_calibrate),Modifier.fillMaxWidth(),enabled=consent && adult && s.signedIn,icon=Icons.Outlined.Mic) {
                if(ContextCompat.checkSelfPermission(context,Manifest.permission.RECORD_AUDIO)==PackageManager.PERMISSION_GRANTED)vm.calibrateVoice() else permission.launch(Manifest.permission.RECORD_AUDIO)
            }
            if(s.calibrationMessage.isNotBlank())Body(if(s.calibrationMessage=="saved")sr(R.string.vl_saved) else s.calibrationMessage)
        }
        if(s.voiceProfileReady)TextButton({dialog="delete"},Modifier.fillMaxWidth()){Text(sr(R.string.vl_delete))}
    }
    if(dialog=="mode")ChoiceDialog(sr(R.string.vl_title),listOf("balanced" to sr(R.string.vl_balanced),"strict" to sr(R.string.vl_strict),"open" to sr(R.string.vl_open)),{vm.pref("isolationMode",it);dialog=""},{dialog=""})
    if(dialog=="noise")ChoiceDialog(sr(R.string.vl_noise),listOf("standard" to sr(R.string.vl_noise_standard),"off" to sr(R.string.vl_noise_off)),{vm.pref("noiseMode",it);dialog=""},{dialog=""})
    if(dialog=="level")ChoiceDialog(sr(R.string.vl_level),listOf("school" to sr(R.string.vl_school),"secondary" to sr(R.string.vl_secondary),"university" to sr(R.string.vl_university)),{vm.pref("level",it);dialog=""},{dialog=""})
    if(dialog=="route")ChoiceDialog(sr(R.string.audio_route),listOf("speaker" to sr(R.string.speaker),"earpiece" to sr(R.string.earpiece))+vm.voice.devices().filterNot {it.equals("Speakerphone",true) || it.equals("Earpiece",true)}.map {it to it},{name->if(name in setOf("speaker","earpiece")){vm.pref("speaker",name=="speaker");vm.voice.route(name=="speaker")}else vm.voice.selectRoute(name);dialog=""},{dialog=""})
    if(dialog=="delete")AlertDialog(onDismissRequest={dialog=""},title={Text(sr(R.string.vl_delete))},text={Body(sr(R.string.vl_delete_body))},confirmButton={TextButton({vm.deleteVoiceProfile();dialog=""}){Text(sr(R.string.delete))}},dismissButton={TextButton({dialog=""}){Text(sr(R.string.cancel))}})
}
