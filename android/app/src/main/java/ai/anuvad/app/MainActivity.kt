package ai.anuvad.app

import android.Manifest
import android.content.*
import android.content.res.Configuration
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.*
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.result.ActivityResultRegistryOwner
import androidx.activity.viewModels
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.*
import androidx.compose.ui.res.stringResource as sr
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import androidx.core.content.ContextCompat
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import androidx.core.view.WindowCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.compose.*
import ai.anuvad.app.model.*
import ai.anuvad.app.ui.*
import kotlinx.coroutines.launch
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.*
import java.io.File
import java.util.Locale

class MainActivity : ComponentActivity() {
    private val vm: AppViewModel by viewModels()
    override fun onCreate(savedInstanceState: Bundle?) {
        installSplashScreen()
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent { Root(vm) }
    }
    override fun onStop() {super.onStop();if(!isChangingConfigurations)vm.background()}
}
fun share(context: Context, name: String, contents: String, mime: String) {
    val directory=File(context.cacheDir,"exports").apply {mkdirs()}
    val file=File(directory,name).apply {writeText(contents)}
    val uri=FileProvider.getUriForFile(context,"${context.packageName}.files",file)
    val intent=Intent(Intent.ACTION_SEND).apply {type=mime;putExtra(Intent.EXTRA_STREAM,uri);clipData=ClipData.newRawUri("Export",uri);addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)}
    context.startActivity(Intent.createChooser(intent,"Export"))
}
@Composable fun Root(vm: AppViewModel) {
    val s by vm.state.collectAsStateWithLifecycle()
    val context=LocalContext.current
    val activityView=LocalView.current
    val resultOwner=requireNotNull(LocalActivityResultRegistryOwner.current)
    val config=LocalConfiguration.current
    val locale=when(s.prefs.language){"mr-IN"->"mr";"hi-IN"->"hi";else->"en"}
    val localized=remember(context,locale,config) {context.createConfigurationContext(Configuration(config).apply {setLocale(Locale.forLanguageTag(locale))})}
    val dark=when(s.prefs.theme){"light"->false;"dark"->true;else->isSystemInDarkTheme()}
    SideEffect {
        activityView.keepScreenOn=s.calibrating || s.classroom.sessionId.isNotBlank() || s.classroom.status=="connecting"
        (context as? ComponentActivity)?.let { activity ->
            WindowCompat.getInsetsController(activity.window,activity.window.decorView).apply {
                isAppearanceLightStatusBars=!dark
                isAppearanceLightNavigationBars=!dark
            }
        }
    }
    DisposableEffect(activityView) {onDispose {activityView.keepScreenOn=false}}
    AnuvadTheme(dark) {
        CompositionLocalProvider(LocalContext provides localized,LocalConfiguration provides localized.resources.configuration,LocalActivityResultRegistryOwner provides resultOwner) {
            if(!s.loaded)Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background))
            else AppNavigation(vm,s,context)
        }
    }
}
@Composable fun AppNavigation(vm: AppViewModel, s: AppState, activityContext: Context) {
    val nav=rememberNavController()
    val entry by nav.currentBackStackEntryAsState()
    val route=entry?.destination?.route
    val scope=rememberCoroutineScope()
    var subject by rememberSaveable {mutableStateOf("Auto")}
    var topic by rememberSaveable {mutableStateOf("")}
    var consent by remember {mutableStateOf(false)}
    var micDenied by remember {mutableStateOf(false)}
    val permission=rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {granted -> if(granted)vm.start(subject,topic) else micDenied=true}
    fun go(dest: String) {nav.navigate(dest){launchSingleTop=true}}
    fun begin() {
        if(!s.signedIn)go("auth") else if(s.prefs.backend.isBlank())go("setup") else consent=true
    }
    val back: ()->Unit={if(!nav.popBackStack())go("home")}
    val startRoute=if(!s.prefs.onboarded)"onboarding" else if(!s.signedIn)"auth" else "home"
    LaunchedEffect(s.signedIn) {if(s.signedIn && route=="auth")nav.navigate("home"){popUpTo("auth"){inclusive=true}}}
    LaunchedEffect(s.summary) {if(s.summary!=null && route=="classroom")go("summary")}
    Scaffold(containerColor=MaterialTheme.colorScheme.background,contentWindowInsets=WindowInsets.safeDrawing) {padding ->
        Box(Modifier.fillMaxSize().padding(padding)) {
            NavHost(nav,startDestination=startRoute,modifier=Modifier.fillMaxSize()) {
                composable("onboarding") {Onboarding {vm.pref("onboarded",true);nav.navigate(if(s.signedIn)"home" else "auth"){popUpTo("onboarding"){inclusive=true}}}}
                composable("auth") {SignIn(s,vm.auth.configured,{vm.signIn(activityContext)},{nav.navigate("home"){popUpTo("auth"){inclusive=true}}},{go("privacy")},{go("setup")})}
                composable("home") {Home(s,{vm.pref("language",it)},{sub,top->subject=sub;topic=top;go("classroom")},{go("settings")},{go("history")},{vm.openSaved(it);go("summary")},{go("voicelock")},{sub,top->subject=sub;topic=top})}
                composable("settings") {Settings(s,vm,{go("auth")},{go("privacy")},{go("engineering")},{go("evaluation")},{go("setup")},{go("onboarding")},{go("voicelock")})}
                composable("voicelock") {VoiceLockScreen(s,vm,back)}
                composable("history") {History(s,back,{vm.openSaved(it);go("summary")})}
                composable("classroom") {ClassroomScreen(s,vm,subject,topic,back,{begin()},{go("auth")},{go("engineering")})}
                composable("summary") {Summary(s,back,{s.summary?.let {vm.delete(it.id)}},{s.summary?.let {share(activityContext,"Anuvad-session-${it.id}.json",json.encodeToString(buildJsonObject {put("session_id",it.id);put("title",it.title);put("duration_ms",it.duration);put("language",it.language);put("captions",json.parseToJsonElement(it.transcript));put("metrics",json.parseToJsonElement(it.metrics))}),"application/json")}})}
                composable("setup") {Setup(s,vm,back)}
                composable("privacy") {Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),verticalArrangement=Arrangement.spacedBy(16.dp)){PageTitle(sr(R.string.privacy),back);SoftCard(Modifier.fillMaxWidth()){Body(sr(R.string.privacy_body))}}}
                composable("engineering") {Engineering(s,back,{csv ->
                    val c=s.classroom
                    val contents=if(csv)"name,value_ms,clock,turn_id\n"+c.metrics.joinToString("\n") {"\"${it.name.replace("\"","\"\"")}\",${it.value_ms},\"${it.clock.replace("\"","\"\"")}\",${it.turn}"} else json.encodeToString(c)
                    share(activityContext,if(csv)"Anuvad-metrics.csv" else "Anuvad-telemetry.json",contents,if(csv)"text/csv" else "application/json")
                },{go("evaluation")})}
                composable("evaluation") {Evaluation(s,vm,back,{scope.launch {try {share(activityContext,"EVAL_REPORT.md",vm.evaluationReport(),"text/markdown")}catch(e:Exception){vm.error(e.message ?: "Report export failed")}}})}
            }
            if(route in setOf("home","settings")) Surface(Modifier.align(Alignment.BottomCenter).padding(bottom=16.dp).widthIn(max=360.dp).padding(horizontal=36.dp),shape=CircleShape,color=MaterialTheme.colorScheme.surface,shadowElevation=6.dp) {
                Row(Modifier.padding(6.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                    IconButton({nav.navigate("home"){popUpTo("home");launchSingleTop=true}},Modifier.size(52.dp)){Icon(Icons.Outlined.Home,sr(R.string.home))}
                    Button({go("classroom")},Modifier.weight(1f).height(56.dp),shape=CircleShape,colors=ButtonDefaults.buttonColors(containerColor=Ink,contentColor=Color.White)) {Icon(Icons.Outlined.Mic,sr(R.string.start_learning),Modifier.size(24.dp))}
                    IconButton({go("settings")},Modifier.size(52.dp)){Icon(Icons.Outlined.Settings,sr(R.string.settings))}
                }
            }
        }
    }
    if(consent)AlertDialog(onDismissRequest={consent=false},title={Text(sr(R.string.start_learning))},text={Body(sr(R.string.mic_consent))},confirmButton={TextButton({consent=false;if(ContextCompat.checkSelfPermission(activityContext,Manifest.permission.RECORD_AUDIO)==android.content.pm.PackageManager.PERMISSION_GRANTED)vm.start(subject,topic) else permission.launch(Manifest.permission.RECORD_AUDIO)}){Text(sr(R.string.start_session))}},dismissButton={TextButton({consent=false}){Text(sr(R.string.cancel))}})
    if(micDenied)AlertDialog(onDismissRequest={micDenied=false},title={Text(sr(R.string.mic_denied))},confirmButton={TextButton({micDenied=false;activityContext.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,Uri.parse("package:${activityContext.packageName}")))}){Text(sr(R.string.open_app_settings))}},dismissButton={TextButton({micDenied=false}){Text(sr(R.string.close))}})
    if(s.error!=null)AlertDialog(onDismissRequest=vm::clearError,title={Text(sr(R.string.error))},text={Body(s.error)},confirmButton={TextButton(vm::clearError){Text(sr(R.string.close))}})
}
