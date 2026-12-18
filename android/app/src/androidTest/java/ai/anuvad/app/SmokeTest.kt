package ai.anuvad.app

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.test.core.app.ActivityScenario
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.ext.junit.runners.AndroidJUnit4
import ai.anuvad.app.data.PreferenceStore
import kotlinx.coroutines.runBlocking
import org.junit.*
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SmokeTest {
    @get:Rule val compose=createEmptyComposeRule()
    private var scenario: ActivityScenario<MainActivity>?=null
    @Before fun prepare() {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        runBlocking {PreferenceStore(context).apply {set("language","en-IN");set("onboarded",true);set("engineering",true)}}
        scenario=ActivityScenario.launch(MainActivity::class.java)
        compose.waitUntil(15000) {compose.onAllNodesWithText("Explore the app").fetchSemanticsNodes().isNotEmpty()}
    }
    @After fun close() {scenario?.close()}
    private fun explore() {compose.onNodeWithText("Explore the app").performScrollTo().performClick();compose.waitForIdle()}
    @Test fun unconfiguredAuthIsHonestAndHomeHasNoFixtures() {
        if(BuildConfig.FIREBASE_APP_ID.isBlank())compose.onNodeWithText("Setup required").assertExists()
        else compose.onNodeWithText("Continue with Google").assertExists()
        explore()
        compose.onNode(hasScrollToIndexAction()).performScrollToNode(hasText("Your next discovery starts here"))
        compose.onNodeWithText("Your next discovery starts here").assertIsDisplayed()
    }
    @Test fun classroomStartsSilentAndRequiresAuthentication() {
        explore()
        compose.onAllNodesWithText("Start learning")[0].performClick()
        compose.onNodeWithText("Live Classroom").assertExists()
        compose.onNodeWithText("Ready when you are").assertExists()
        compose.onNodeWithText("00:00").assertExists()
        compose.onNodeWithText("Connect classroom").performClick()
        compose.onNodeWithText("Continue with Google").assertExists()
    }
    @Test fun settingsEngineeringAndUnmeasuredTelemetryWork() {
        explore()
        compose.onAllNodesWithContentDescription("Settings").onLast().performClick()
        compose.onNode(hasScrollToIndexAction()).performScrollToNode(hasTestTag("settings-Engineering"))
        compose.onNodeWithTag("settings-Engineering").performClick()
        compose.onNodeWithText("Audible TTFA p50").performScrollTo().assertExists()
        compose.onAllNodesWithText("Not measured").onFirst().assertExists()
    }
    @Test fun voiceLockSettingsAndConsentUiRenderCleanly() {
        explore()
        compose.onAllNodesWithContentDescription("Settings").onLast().performClick()
        compose.onNodeWithTag("settings-VoiceLock AI").performScrollTo().performClick()
        compose.onNodeWithText("Personalized Voice Isolation").assertExists()
        compose.onNodeWithText("Balanced").assertExists()
        compose.onNodeWithText("Calibrate voice · 8 seconds").performScrollTo().assertExists()
    }
    @Test fun historySearchIsActualAndEmpty() {
        explore()
        compose.onNodeWithContentDescription("Search your sessions").performClick()
        compose.onNodeWithText("Learning history").assertExists()
        compose.onNodeWithText("Search your sessions").performTextInput("Dijkstra")
        compose.onNodeWithText("Your next discovery starts here").assertExists()
    }
    @Test fun appSurvivesActivityRecreation() {
        explore()
        scenario!!.recreate()
        compose.waitForIdle()
        compose.onNodeWithText("A little curiosity.\nA whole new understanding.").assertExists()
    }
}
