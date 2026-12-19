@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class, androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
package ai.anuvad.app.ui

import ai.anuvad.app.*
import ai.anuvad.app.R
import ai.anuvad.app.data.*
import ai.anuvad.app.model.*
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.shape.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource as sr
import androidx.compose.ui.text.font.*
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.*
import kotlinx.serialization.json.*
import java.text.DateFormat
import java.util.Date

@Composable fun PageTitle(title: String, back: ()->Unit, trailing: @Composable ()->Unit = {}) {
    BoxWithConstraints(Modifier.fillMaxWidth().padding(bottom=16.dp)) {
        val compact=maxWidth<340.dp || androidx.compose.ui.platform.LocalDensity.current.fontScale>1.25f
        Column {
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                RoundIcon(Icons.Outlined.ArrowBack,sr(R.string.back),back)
                Spacer(Modifier.width(12.dp))
                Text(title,Modifier.weight(1f),fontSize=22.sp,fontWeight=FontWeight.Medium,maxLines=2,overflow=androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                if(!compact)trailing()
            }
            if(compact)Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.End) {trailing()}
        }
    }
}
@Composable fun SectionTitle(text: String, action: String?=null, click: ()->Unit={}) {
    Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) { Text(text,Modifier.weight(1f),fontSize=17.sp,fontWeight=FontWeight.Medium);if(action!=null)TextButton(click) { Text(action) } }
}
@Composable fun Body(text: String, modifier: Modifier=Modifier) { Text(text,modifier,color=MaterialTheme.colorScheme.onSurfaceVariant,fontSize=14.sp,lineHeight=22.sp) }
@Composable fun LanguageMenu(language: String, select: (String)->Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        TextButton({open=true}) { Icon(Icons.Outlined.Language,null,Modifier.size(18.dp));Spacer(Modifier.width(6.dp));Text(languageName(language));Icon(Icons.Outlined.ExpandMore,null) }
        DropdownMenu(open,{open=false}) { for(code in listOf("mr-IN","hi-IN","en-IN")) DropdownMenuItem({Text(languageName(code))},{select(code);open=false}) }
    }
}
@Composable fun Onboarding(done: ()->Unit) {
    var page by rememberSaveable { mutableIntStateOf(0) }
    val titles=listOf(R.string.onboard_one,R.string.onboard_two,R.string.onboard_three)
    val bodies=listOf(R.string.onboard_one_body,R.string.onboard_two_body,R.string.onboard_three_body)
    Column(Modifier.fillMaxSize().padding(24.dp).verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(24.dp)) {
        Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) { Wordmark();Spacer(Modifier.weight(1f));TextButton(done) { Text(sr(R.string.skip)) } }
        Spacer(Modifier.height(24.dp))
        SoftCard(Modifier.fillMaxWidth().heightIn(min=240.dp)) {
            Box(Modifier.fillMaxWidth().height(200.dp),contentAlignment=Alignment.Center) {
                if(page==0) { WaveMark(Modifier.size(160.dp,110.dp)) }
                if(page==1) { Icon(Icons.Outlined.Mic,null,Modifier.size(96.dp),Orange) }
                if(page==2) { NotebookArt(Modifier.size(220.dp,160.dp)) }
            }
        }
        Row(horizontalArrangement=Arrangement.spacedBy(6.dp)) { repeat(3) { Surface(Modifier.size(if(it==page)24.dp else 8.dp,6.dp),shape=CircleShape,color=if(it==page)Orange else MaterialTheme.colorScheme.outlineVariant) {} } }
        Text(sr(titles[page]),fontSize=34.sp,fontWeight=FontWeight.Medium,lineHeight=42.sp,letterSpacing=(-1).sp)
        Body(sr(bodies[page]))
        PrimaryButton(sr(if(page==2)R.string.get_started else R.string.next),Modifier.fillMaxWidth(),icon=Icons.Outlined.ArrowForward) { if(page<2)page++ else done() }
        Body(sr(R.string.tagline))
    }
}
@Composable fun SignIn(s: AppState, configured: Boolean, signIn: ()->Unit, explore: ()->Unit, privacy: ()->Unit, setup: ()->Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),verticalArrangement=Arrangement.spacedBy(24.dp)) {
        Wordmark();Spacer(Modifier.height(24.dp))
        WaveMark(Modifier.size(90.dp,70.dp))
        Text(sr(R.string.signin_title),fontSize=38.sp,fontWeight=FontWeight.Medium,lineHeight=46.sp,letterSpacing=(-1).sp)
        Body(sr(R.string.signin_body))
        if(!configured) SoftCard { Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)) { Icon(Icons.Outlined.Build,null,tint=Orange);Text(sr(R.string.setup_required),fontWeight=FontWeight.Medium) };Body(sr(R.string.auth_setup));TextButton(setup) {Text(sr(R.string.connection))} }
        PrimaryButton(sr(R.string.google_signin),Modifier.fillMaxWidth(),enabled=!s.busy,icon=Icons.Outlined.AccountCircle,onClick=signIn)
        if(s.busy) LinearProgressIndicator(Modifier.fillMaxWidth())
        TextButton(explore,Modifier.fillMaxWidth()) { Text(sr(R.string.explore)) }
        TextButton(privacy,Modifier.fillMaxWidth()) { Text(sr(R.string.privacy)) }
    }
}
@Composable fun Home(s: AppState, language: (String)->Unit, start: (String,String)->Unit, settings: ()->Unit, history: ()->Unit, open: (SavedSession)->Unit, voiceLock: ()->Unit = settings, onFormChange: (String,String)->Unit = {_,_->}) {
    var subject by rememberSaveable { mutableStateOf("Auto") }
    var topic by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(subject,topic){onFormChange(subject,topic)}
    val subjects=listOf("Auto" to R.string.auto_detect,"Maths" to R.string.maths,"Physics" to R.string.physics,"Chemistry" to R.string.chemistry,"Computer Science" to R.string.computer_science)
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(start=24.dp,end=24.dp,top=16.dp,bottom=120.dp),verticalArrangement=Arrangement.spacedBy(24.dp)) {
        item { FlowRow(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween,verticalArrangement=Arrangement.spacedBy(8.dp)) { Wordmark();Row {RoundIcon(Icons.Outlined.Search,sr(R.string.search),history);Spacer(Modifier.width(6.dp));RoundIcon(Icons.Outlined.PersonOutline,sr(R.string.settings),settings)} } }
        item { Column(verticalArrangement=Arrangement.spacedBy(10.dp)) { Text(sr(R.string.greeting),fontSize=30.sp,lineHeight=38.sp,letterSpacing=(-.7).sp,fontWeight=FontWeight.Medium);Body(sr(R.string.home_caption)) } }
        item { SoftCard(Modifier.fillMaxWidth()) {
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) { Text(sr(R.string.language),Modifier.weight(1f),fontSize=13.sp,color=MaterialTheme.colorScheme.onSurfaceVariant);LanguageMenu(s.prefs.language,language) }
            SectionTitle(sr(R.string.subject))
            FlowRow(horizontalArrangement=Arrangement.spacedBy(8.dp),verticalArrangement=Arrangement.spacedBy(2.dp)) { subjects.forEach { (name,label) -> FilterChip(subject==name,{subject=name},label={Text(sr(label),fontSize=13.sp)},leadingIcon={Icon(when(name){"Maths"->Icons.Outlined.Functions;"Physics"->Icons.Outlined.Bolt;"Chemistry"->Icons.Outlined.Science;"Computer Science"->Icons.Outlined.Code;else->Icons.Outlined.AutoAwesome},null,Modifier.size(16.dp))},shape=CircleShape,colors=FilterChipDefaults.filterChipColors(selectedContainerColor=Ink,selectedLabelColor=Color.White)) } }
            OutlinedTextField(topic,{topic=it.take(200)},Modifier.fillMaxWidth(),placeholder={Text(sr(R.string.topic),fontSize=14.sp)},singleLine=true,shape=RoundedCornerShape(16.dp))
            PrimaryButton(sr(R.string.start_learning),Modifier.fillMaxWidth(),icon=Icons.Outlined.Mic) {start(subject,topic)}
        } }
        item {Surface(Modifier.fillMaxWidth().clickable(onClick=voiceLock),shape=RoundedCornerShape(24.dp),color=MaterialTheme.colorScheme.surface){
            Row(Modifier.padding(18.dp),horizontalArrangement=Arrangement.spacedBy(14.dp),verticalAlignment=Alignment.CenterVertically){
                Surface(shape=CircleShape,color=Orange.copy(alpha=.10f)){Icon(Icons.Outlined.RecordVoiceOver,null,Modifier.padding(12.dp).size(23.dp),tint=MaterialTheme.colorScheme.primary)}
                Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(3.dp)){Text(sr(R.string.vl_title),fontWeight=FontWeight.Medium,fontSize=16.sp);Text(sr(if(s.voiceProfileReady)R.string.vl_saved else R.string.vl_subtitle),fontSize=12.sp,color=MaterialTheme.colorScheme.onSurfaceVariant)}
                Icon(Icons.Outlined.ChevronRight,null,Modifier.size(20.dp),tint=MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }}
        item { SectionTitle(sr(R.string.recent),sr(R.string.all_sessions),history) }
        if(s.history.isEmpty()) item { EmptyHistory() }
        items(s.history.take(3),key={it.id}) { SessionCard(it,{open(it)}) }
    }
}
@Composable fun EmptyHistory() {
    SoftCard(Modifier.fillMaxWidth()) { Column(Modifier.fillMaxWidth(),horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(8.dp)) { NotebookArt(Modifier.size(128.dp,90.dp));Text(sr(R.string.empty_history),fontSize=16.sp,fontWeight=FontWeight.Medium,textAlign=TextAlign.Center);Body(sr(R.string.empty_history_body),Modifier.fillMaxWidth()) } }
}
@Composable fun SessionCard(s: SavedSession, onClick: ()->Unit) {
    SoftCard(Modifier.fillMaxWidth().clickable(onClick=onClick)) {
        Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) { Surface(shape=CircleShape,color=MaterialTheme.colorScheme.surfaceVariant) { Icon(Icons.Outlined.GraphicEq,null,Modifier.padding(14.dp).size(22.dp)) };Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(6.dp)) { Text(s.title,fontSize=16.sp,fontWeight=FontWeight.Medium);Body(DateFormat.getDateInstance(DateFormat.MEDIUM).format(Date(s.date))+" · "+languageName(s.language)) } }
        HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant)
        Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(6.dp)) {Icon(Icons.Outlined.Schedule,null,Modifier.size(15.dp));Text(duration(s.duration),fontSize=13.sp);Spacer(Modifier.weight(1f));Body(s.subject)}
    }
}
@Composable fun History(s: AppState, back: ()->Unit, open: (SavedSession)->Unit) {
    var query by rememberSaveable {mutableStateOf("")}
    val results=remember(query,s.history) {s.history.filter { (it.title+" "+it.subject+" "+it.language).contains(query,ignoreCase=true) }}
    Column(Modifier.fillMaxSize().padding(24.dp),verticalArrangement=Arrangement.spacedBy(16.dp)) {
        PageTitle(sr(R.string.history),back)
        OutlinedTextField(query,{query=it},Modifier.fillMaxWidth(),placeholder={Text(sr(R.string.search))},leadingIcon={Icon(Icons.Outlined.Search,null)},shape=CircleShape,singleLine=true)
        LazyColumn(verticalArrangement=Arrangement.spacedBy(12.dp),contentPadding=PaddingValues(bottom=24.dp)) { if(s.history.isEmpty())item {EmptyHistory()} else if(results.isEmpty())item {Body(sr(R.string.no_results))};items(results,key={it.id}) { SessionCard(it,{open(it)}) } }
    }
}
@Composable fun SettingsRow(icon: ImageVector, title: String, subtitle: String?=null, click: ()->Unit={}, trailing: @Composable ()->Unit={Icon(Icons.Outlined.ChevronRight,null,Modifier.size(18.dp))}) {
    Surface(Modifier.fillMaxWidth().testTag("settings-$title").clickable(onClick=click),shape=RoundedCornerShape(24.dp),color=MaterialTheme.colorScheme.surface,shadowElevation=1.dp) {
        Row(Modifier.padding(horizontal=12.dp,vertical=8.dp).heightIn(min=48.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) {
            Surface(shape=CircleShape,color=MaterialTheme.colorScheme.surfaceVariant) {Icon(icon,null,Modifier.padding(12.dp).size(20.dp))}
            Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(3.dp)) {Text(title,fontSize=14.sp,fontWeight=FontWeight.Medium);if(subtitle!=null)Text(subtitle,fontSize=12.sp,color=MaterialTheme.colorScheme.onSurfaceVariant)}
            trailing()
        }
    }
}
@Composable fun Settings(s: AppState, vm: AppViewModel, signIn: ()->Unit, privacy: ()->Unit, engineering: ()->Unit, evaluation: ()->Unit, setup: ()->Unit, replay: ()->Unit, voiceLock: ()->Unit = {}) {
    var dialog by remember {mutableStateOf("")}
    val context=LocalContext.current
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(24.dp,16.dp,24.dp,120.dp),verticalArrangement=Arrangement.spacedBy(10.dp)) {
        item { Text(sr(R.string.settings),Modifier.padding(bottom=16.dp),fontSize=30.sp,fontWeight=FontWeight.Medium) }
        item { SoftCard(Modifier.fillMaxWidth()) { WaveMark(Modifier.size(38.dp,28.dp));Text("Anuvad AI",fontSize=21.sp,fontWeight=FontWeight.Medium);Body(sr(R.string.tagline));TextButton({if(!s.signedIn)signIn()}) {Text(sr(if(s.signedIn)R.string.signed_in else R.string.not_signed_in))} } }
        item {SectionTitle(sr(R.string.preferences))}
        item {SettingsRow(Icons.Outlined.RecordVoiceOver,sr(R.string.vl_title),sr(R.string.vl_subtitle),voiceLock)}
        item {SettingsRow(Icons.Outlined.Language,sr(R.string.language),click={dialog="language"},trailing={LanguageMenu(s.prefs.language){vm.pref("language",it)}})}
        item {SettingsRow(Icons.Outlined.LightMode,sr(R.string.theme),sr(when(s.prefs.theme){"dark"->R.string.dark;"light"->R.string.light;else->R.string.system}),{dialog="theme"})}
        item {SettingsRow(Icons.Outlined.VolumeUp,sr(R.string.audio_route),sr(if(s.prefs.speaker)R.string.speaker else R.string.earpiece),{vm.pref("speaker",!s.prefs.speaker)})}
        item {SettingsRow(Icons.Outlined.History,sr(R.string.save_history),sr(R.string.save_history_body),{vm.pref("history",!s.prefs.saveHistory)},trailing={Switch(s.prefs.saveHistory,{vm.pref("history",it)})})}
        item {SettingsRow(Icons.Outlined.Lock,sr(R.string.privacy),click=privacy)}
        item {SettingsRow(Icons.Outlined.RestartAlt,sr(R.string.replay),click=replay)}
        item {SettingsRow(Icons.Outlined.DeleteOutline,sr(R.string.clear_history),click={dialog="clear"})}
        item {SectionTitle(sr(R.string.engineering))}
        item {SettingsRow(Icons.Outlined.CloudQueue,sr(R.string.connection),s.health,setup)}
        item {SettingsRow(Icons.Outlined.Tune,sr(R.string.engineering_mode),click={vm.pref("engineering",!s.prefs.engineering)},trailing={Switch(s.prefs.engineering,{vm.pref("engineering",it)})})}
        if(s.prefs.engineering) {
            item {SettingsRow(Icons.Outlined.Insights,sr(R.string.engineering),click=engineering)}
            item {SettingsRow(Icons.Outlined.Science,sr(R.string.evaluation),click=evaluation)}
        }
        item {SettingsRow(Icons.Outlined.Info,sr(R.string.version),"${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})",trailing={})}
        if(s.signedIn)item {TextButton({dialog="signout"},Modifier.fillMaxWidth()){Text(sr(R.string.signout))}}
    }
    if(dialog=="theme") ChoiceDialog(sr(R.string.theme),listOf("system" to sr(R.string.system),"light" to sr(R.string.light),"dark" to sr(R.string.dark)),{vm.pref("theme",it);dialog=""},{dialog=""})
    if(dialog=="language") ChoiceDialog(sr(R.string.language),listOf("mr-IN" to "मराठी","hi-IN" to "हिन्दी","en-IN" to "English"),{vm.pref("language",it);dialog=""},{dialog=""})
    if(dialog=="clear" || dialog=="signout") AlertDialog(onDismissRequest={dialog=""},title={Text(sr(if(dialog=="clear")R.string.clear_history else R.string.signout))},text={Body(sr(if(dialog=="clear")R.string.clear_body else R.string.signout_body))},confirmButton={TextButton({if(dialog=="clear")vm.clearHistory() else vm.signOut(context);dialog=""}) {Text(sr(if(dialog=="clear")R.string.delete else R.string.signout))}},dismissButton={TextButton({dialog=""}){Text(sr(R.string.cancel))}})
}
@Composable fun ChoiceDialog(title: String, options: List<Pair<String,String>>, select: (String)->Unit, dismiss: ()->Unit) {
    AlertDialog(onDismissRequest=dismiss,title={Text(title)},text={Column {options.forEach { (id,label) -> TextButton({select(id)},Modifier.fillMaxWidth().heightIn(min=48.dp)) {Text(label)} }}},confirmButton={},dismissButton={TextButton(dismiss){Text(sr(R.string.cancel))}})
}

@Composable fun ClassroomScreen(s: AppState, vm: AppViewModel, subject: String, topic: String, back: ()->Unit, connect: ()->Unit, signIn: ()->Unit, engineering: ()->Unit) {
    val c=s.classroom
    val active=c.sessionId.isNotBlank() || c.status=="connecting"
    var ending by remember {mutableStateOf(false)}
    var tab by rememberSaveable {mutableIntStateOf(0)}
    var routes by remember {mutableStateOf(false)}
    val context=LocalContext.current
    val routePermission=androidx.activity.compose.rememberLauncherForActivityResult(androidx.activity.result.contract.ActivityResultContracts.RequestPermission()) { granted ->
        if(granted)vm.voice.refreshRouting()
        routes=true
    }
    var newTopic by rememberSaveable {mutableStateOf("")}
    val levels=vm.levels.collectAsState()
    Column(Modifier.fillMaxSize().padding(horizontal=24.dp,vertical=12.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
        PageTitle(sr(R.string.classroom),{if(active)ending=true else back()}) {if(active)Text(languageName(s.prefs.language),fontSize=13.sp,color=MaterialTheme.colorScheme.onSurfaceVariant) else LanguageMenu(s.prefs.language){vm.pref("language",it)}}
        BoxWithConstraints(Modifier.weight(1f)) {
            val wide=maxWidth>=650.dp
            val compact=maxHeight<520.dp
            val audio: @Composable ()->Unit={
                SoftCard(Modifier.fillMaxWidth()) {
                    Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.Center) {
                        Surface(shape=CircleShape,color=Orange.copy(alpha=.1f)) { Text(sr(statusRes(if(c.muted)"muted" else c.status)),Modifier.padding(horizontal=14.dp,vertical=8.dp),color=MaterialTheme.colorScheme.primary,fontSize=12.sp) }
                    }
                    if(c.voiceLockState!="off")Text(sr(when(c.voiceLockState){"listening"->R.string.vl_listening;"filtered"->R.string.vl_filtered;"unclear"->R.string.vl_unclear;"recalibrate"->R.string.vl_recalibrate_recommended;else->R.string.vl_active}),color=MaterialTheme.colorScheme.primary,fontSize=11.sp)
                    AudioWave(levels,Modifier.fillMaxWidth().height(if(compact)52.dp else 105.dp).padding(horizontal=8.dp))
                    Text(duration(c.durationMs),Modifier.fillMaxWidth(),fontSize=if(compact)32.sp else 42.sp,fontWeight=FontWeight.Normal,textAlign=TextAlign.Center,letterSpacing=(-1).sp)
                    if(!compact) {
                        Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.Center) {Text(if(c.status=="speaking")sr(R.string.tutor) else sr(R.string.you),fontSize=12.sp,color=MaterialTheme.colorScheme.onSurfaceVariant)}
                        Body(c.topic.ifBlank {if(c.subject=="Auto")sr(R.string.auto_detect) else c.subject},Modifier.fillMaxWidth())
                    }
                }
            }
            val conversation: @Composable ()->Unit={
                Column(Modifier.fillMaxSize(),verticalArrangement=Arrangement.spacedBy(8.dp)) {
                    PrimaryTabRow(tab,containerColor=Color.Transparent) {Tab(tab==0,{tab=0},text={Text(sr(R.string.live_transcript),fontSize=13.sp)});Tab(tab==1,{tab=1},text={Text(sr(R.string.smartboard),fontSize=13.sp)})}
                    Surface(Modifier.weight(1f).fillMaxWidth(),shape=RoundedCornerShape(26.dp),color=MaterialTheme.colorScheme.surface) {
                        if(tab==0) Transcript(c.captions) else Smartboard(c.visuals)
                    }
                }
            }
            if(wide) Row(horizontalArrangement=Arrangement.spacedBy(16.dp)) {Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(12.dp)) {audio();if(c.error!=null)Body(c.error)};Box(Modifier.weight(1f)){conversation()}}
            else Column(verticalArrangement=Arrangement.spacedBy(12.dp)) {
                if(!active) Column(Modifier.weight(1f).verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(12.dp)) { audio();Body(sr(R.string.mic_consent));if(c.error!=null)Body(c.error);if(!s.signedIn)TextButton(signIn){Text(sr(R.string.google_signin))} }
                else {audio();Box(Modifier.weight(1f)){conversation()}}
            }
        }
        if(c.error!=null && active) Body(c.error)
        if(active && c.status=="speaking")OutlinedButton(vm::interruptTutor,Modifier.fillMaxWidth().heightIn(min=48.dp)){
            Icon(Icons.Outlined.RecordVoiceOver,null,Modifier.size(18.dp));Spacer(Modifier.width(8.dp));Text(sr(R.string.stop_and_listen))
        }
        if(active)Text(if(c.subject=="Auto")sr(R.string.auto_detect) else "${c.subject} · ${c.topic}",fontSize=12.sp,color=MaterialTheme.colorScheme.primary,maxLines=2)
        if(s.prefs.engineering && active) Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {Text("${c.network} · ${c.metrics.size} events",Modifier.weight(1f),fontSize=11.sp,color=MaterialTheme.colorScheme.onSurfaceVariant);TextButton(engineering){Text("HUD",fontSize=12.sp)}}
        if(active) {
            if(tab==1) Row(verticalAlignment=Alignment.CenterVertically) {OutlinedTextField(newTopic,{newTopic=it.take(200)},Modifier.weight(1f),placeholder={Text(sr(R.string.topic),fontSize=12.sp)},singleLine=true,shape=CircleShape);TextButton({vm.keyterms(newTopic);newTopic=""},enabled=newTopic.isNotBlank()){Text(sr(R.string.save))}}
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(8.dp),verticalAlignment=Alignment.CenterVertically) {
                RoundIcon(if(c.muted)Icons.Outlined.MicOff else Icons.Outlined.Mic,sr(if(c.muted)R.string.unmute else R.string.mute)){vm.mute()}
                RoundIcon(Icons.Outlined.VolumeUp,sr(R.string.audio_route)){
                    if(android.os.Build.VERSION.SDK_INT>=31 && androidx.core.content.ContextCompat.checkSelfPermission(context,android.Manifest.permission.BLUETOOTH_CONNECT)!=android.content.pm.PackageManager.PERMISSION_GRANTED)routePermission.launch(android.Manifest.permission.BLUETOOTH_CONNECT) else routes=true
                }
                PrimaryButton(sr(R.string.end_session),Modifier.weight(1f),icon=Icons.Outlined.Stop){ending=true}
            }
        } else PrimaryButton(sr(if(c.status=="error")R.string.retry else R.string.start_session),Modifier.fillMaxWidth(),icon=Icons.Outlined.Mic,onClick=connect)
    }
    if(ending) AlertDialog(onDismissRequest={ending=false},title={Text(sr(R.string.end_session))},text={Body(sr(R.string.end_body))},confirmButton={TextButton({ending=false;vm.end();if(c.sessionId.isBlank())back()}){Text(sr(R.string.end_session))}},dismissButton={TextButton({ending=false}){Text(sr(R.string.cancel))}})
    if(routes) ChoiceDialog(sr(R.string.audio_route),vm.voice.devices().map {it to it},{vm.voice.selectRoute(it);routes=false},{routes=false})
    androidx.activity.compose.BackHandler(active) {ending=true}
}
fun statusRes(s: String)=when(s){"connecting"->R.string.connecting;"listening"->R.string.listening;"thinking"->R.string.thinking;"speaking"->R.string.speaking;"interrupted"->R.string.interrupted;"muted"->R.string.muted;"reconnecting"->R.string.reconnecting;"disconnected"->R.string.disconnected;"error"->R.string.error;else->R.string.idle}
@Composable fun Transcript(captions: List<Caption>) {
    val list=rememberLazyListState()
    val nearBottom by remember {derivedStateOf {list.layoutInfo.visibleItemsInfo.lastOrNull()?.index?.let {it>=captions.size-3} ?: true}}
    LaunchedEffect(captions) {if(nearBottom && captions.isNotEmpty())list.animateScrollToItem(captions.lastIndex)}
    LazyColumn(Modifier.fillMaxSize(),state=list,contentPadding=PaddingValues(20.dp),verticalArrangement=Arrangement.spacedBy(18.dp)) {
        if(captions.isEmpty())item {Body(sr(R.string.transcript_empty))}
        items(captions,key={it.id}) { caption -> Column(verticalArrangement=Arrangement.spacedBy(6.dp)) {Text(sr(if(caption.speaker=="student")R.string.you else R.string.tutor),fontSize=11.sp,color=if(caption.speaker=="tutor")MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,fontWeight=FontWeight.Bold);Text(caption.text,fontSize=15.sp,lineHeight=23.sp,color=MaterialTheme.colorScheme.onSurface.copy(alpha=if(caption.final)1f else .7f))} }
    }
}
@Composable fun Smartboard(visuals: List<Visual>) {
    LazyColumn(Modifier.fillMaxSize(),contentPadding=PaddingValues(20.dp),verticalArrangement=Arrangement.spacedBy(16.dp)) {
        if(visuals.isEmpty())item {Body(sr(R.string.board_empty))}
        items(visuals,key={it.id}) { v -> Column(verticalArrangement=Arrangement.spacedBy(8.dp)) {
            Text(v.title,fontWeight=FontWeight.Medium,color=MaterialTheme.colorScheme.primary)
            if(v.kind=="diagram") Diagram(v.content) else Text(v.content,fontFamily=if(v.kind=="code")FontFamily.Monospace else FontFamily.Default,fontSize=if(v.kind=="formula")23.sp else 15.sp,lineHeight=25.sp)
            HorizontalDivider(color=MaterialTheme.colorScheme.outlineVariant)
        } }
    }
}
@Composable fun Diagram(content: String) {
    val nodes=runCatching {json.parseToJsonElement(content).jsonObject["nodes"]?.jsonArray?.map {it.jsonPrimitive.content}?.take(6)}.getOrNull()
    if(nodes==null)Body(content) else Column(verticalArrangement=Arrangement.spacedBy(8.dp)) {nodes.forEachIndexed {i,node -> Surface(shape=RoundedCornerShape(12.dp),color=MaterialTheme.colorScheme.surfaceVariant) {Text(node,Modifier.padding(12.dp))};if(i<nodes.lastIndex)Icon(Icons.Outlined.ArrowDownward,null,Modifier.size(18.dp),tint=Orange)} }
}

@Composable fun Summary(s: AppState, back: ()->Unit, delete: ()->Unit, export: ()->Unit) {
    val summary=s.summary
    var deleting by remember {mutableStateOf(false)}
    Column(Modifier.fillMaxSize().padding(24.dp),verticalArrangement=Arrangement.spacedBy(16.dp)) {
        PageTitle(sr(R.string.history),back)
        Text(sr(R.string.session_summary),fontSize=28.sp,fontWeight=FontWeight.Medium)
        if(summary!=null) {
            SoftCard(Modifier.fillMaxWidth()) {Text(summary.title,fontSize=21.sp);Body("${languageName(summary.language)} · ${duration(summary.duration)}");if(!s.prefs.saveHistory)Body(sr(R.string.not_saved))}
            val captions=remember(summary.transcript) {runCatching {json.decodeFromString<List<Caption>>(summary.transcript)}.getOrDefault(emptyList())}
            Box(Modifier.weight(1f).fillMaxWidth()){Surface(shape=RoundedCornerShape(26.dp),color=MaterialTheme.colorScheme.surface){Transcript(captions)}}
            Row(horizontalArrangement=Arrangement.spacedBy(8.dp)) {PrimaryButton(sr(R.string.export_json),Modifier.weight(1f),icon=Icons.Outlined.IosShare,onClick=export);if(s.history.any {it.id==summary.id})RoundIcon(Icons.Outlined.DeleteOutline,sr(R.string.delete)){deleting=true}}
        } else Body(sr(R.string.empty_history))
    }
    if(deleting)AlertDialog(onDismissRequest={deleting=false},title={Text(sr(R.string.delete))},text={Body(sr(R.string.delete_body))},confirmButton={TextButton({delete();deleting=false;back()}){Text(sr(R.string.delete))}},dismissButton={TextButton({deleting=false}){Text(sr(R.string.cancel))}})
}
