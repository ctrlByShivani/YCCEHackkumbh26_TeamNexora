package ai.anuvad.app.data

import ai.anuvad.app.BuildConfig
import ai.anuvad.app.model.*
import android.content.Context
import androidx.credentials.*
import com.google.android.libraries.identity.googleid.*
import com.google.firebase.*
import com.google.firebase.auth.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withContext
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.delay
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlin.random.Random
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.*
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

class Auth(context: Context) {
    val configured = BuildConfig.FIREBASE_APP_ID.isNotBlank() && BuildConfig.FIREBASE_API_KEY.isNotBlank() && BuildConfig.GOOGLE_WEB_CLIENT_ID.isNotBlank()
    private val firebase: FirebaseAuth? = if (configured) {
        val app = FirebaseApp.getApps(context).firstOrNull() ?: FirebaseApp.initializeApp(context, FirebaseOptions.Builder().setApplicationId(BuildConfig.FIREBASE_APP_ID).setApiKey(BuildConfig.FIREBASE_API_KEY).setProjectId(BuildConfig.FIREBASE_PROJECT_ID).build())
        FirebaseAuth.getInstance(app)
    } else null
    val signedIn get() = firebase?.currentUser != null
    suspend fun signIn(context: Context) {
        check(configured) { "Firebase setup required: add google-services.json and the Google web client ID, then rebuild." }
        val option = GetGoogleIdOption.Builder().setServerClientId(BuildConfig.GOOGLE_WEB_CLIENT_ID).setFilterByAuthorizedAccounts(false).setAutoSelectEnabled(false).build()
        val result = CredentialManager.create(context).getCredential(context, GetCredentialRequest.Builder().addCredentialOption(option).build())
        val credential = result.credential as? CustomCredential ?: error("Unsupported Google credential")
        check(credential.type == GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL) { "Unsupported Google credential" }
        val token = GoogleIdTokenCredential.createFrom(credential.data).idToken
        firebase!!.signInWithCredential(GoogleAuthProvider.getCredential(token, null)).await()
    }
    suspend fun token(force: Boolean = false): String = firebase?.currentUser?.getIdToken(force)?.await()?.token ?: error("Sign in to start a secure session.")
    suspend fun signOut(context: Context) { firebase?.signOut(); CredentialManager.create(context).clearCredentialState(ClearCredentialStateRequest()) }
}
class Backend(private val auth: Auth) {
    private val client = OkHttpClient.Builder().connectTimeout(10, TimeUnit.SECONDS).readTimeout(30, TimeUnit.SECONDS).build()
    fun validateBase(base: String): String {
        val uri = java.net.URI(base.trim())
        val local = BuildConfig.DEBUG && uri.scheme == "http" && uri.host in setOf("10.0.2.2", "localhost", "127.0.0.1")
        require((uri.scheme == "https" || local) && uri.host != null && uri.userInfo == null && uri.query == null && uri.fragment == null) { "Enter an HTTPS backend URL. Debug builds also allow localhost or 10.0.2.2." }
        return base.trim().trimEnd('/')
    }
    suspend fun call(base: String, path: String, body: String? = null, secure: Boolean = true): String {
        val url = validateBase(base) + path
        suspend fun request(force: Boolean): Pair<Int,String> {
            val token = if (secure) auth.token(force) else null
            return suspendCancellableCoroutine { continuation ->
                val builder = Request.Builder().url(url)
                if (token != null) builder.header("Authorization", "Bearer $token")
                if (body != null) builder.post(body.toRequestBody("application/json".toMediaType()))
                val call=client.newCall(builder.build())
                continuation.invokeOnCancellation { call.cancel() }
                call.enqueue(object: Callback {
                    override fun onFailure(call: Call, e: IOException) { if(continuation.isActive)continuation.resumeWithException(e) }
                    override fun onResponse(call: Call,response: Response) {
                        response.use {
                            try {
                                val result=it.code to (it.body?.string() ?: "")
                                if(continuation.isActive)continuation.resume(result)
                            } catch(e:Exception) { if(continuation.isActive)continuation.resumeWithException(e) }
                        }
                    }
                })
            }
        }
        var response = request(false)
        if (response.first == 401 && secure) response = request(true)
        if(body==null || path.endsWith("/end")) {
            var retries=0
            while(response.first in 500..599 && retries<2) {
                delay((250L shl retries)+Random.nextLong(0,150));retries++
                response=request(false)
            }
        }
        if (response.first !in 200..299) {
            val detail = runCatching { json.parseToJsonElement(response.second).jsonObject["detail"]?.jsonPrimitive?.content }.getOrNull()
            throw IOException(detail ?: when(response.first) { 401 -> "Your sign-in has expired. Please sign in again."; 429 -> "Session or provider limit reached. Try again later."; 503 -> "Voice service needs server configuration."; else -> "Backend request failed (${response.first})." })
        }
        return response.second
    }
    suspend fun create(base: String, request: SessionRequest) = json.decodeFromString<SessionToken>(call(base,"/v1/sessions",json.encodeToString(request)))
}
