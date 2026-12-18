import java.util.Properties
plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.ksp)
}
val local = Properties().apply { rootProject.file("local.properties").takeIf { it.exists() }?.inputStream()?.use { load(it) } }
val firebasePackageName = "com.anuvad.in"
val firebase = file("google-services.json").takeIf { it.exists() }?.let { groovy.json.JsonSlurper().parse(it) as Map<*, *> }
val fbProject = firebase?.get("project_info") as? Map<*, *>
val fbClient = (firebase?.get("client") as? List<*>)?.filterIsInstance<Map<*, *>>()?.firstOrNull {
    ((it["client_info"] as? Map<*, *>)?.get("android_client_info") as? Map<*, *>)?.get("package_name") == firebasePackageName
}
require(firebase == null || fbClient != null) { "google-services.json must include Android package $firebasePackageName." }
fun fbString(key: String) = when (key) {
    "appId" -> (fbClient?.get("client_info") as? Map<*, *>)?.get("mobilesdk_app_id") as? String
    "apiKey" -> ((fbClient?.get("api_key") as? List<*>)?.firstOrNull() as? Map<*, *>)?.get("current_key") as? String
    "webId" -> (fbClient?.get("oauth_client") as? List<*>)?.filterIsInstance<Map<*, *>>()?.firstOrNull { (it["client_type"] as? Number)?.toInt() == 3 }?.get("client_id") as? String
    else -> fbProject?.get("project_id") as? String
} ?: ""
fun quote(s: String) = "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\""
android {
    namespace = "ai.anuvad.app"
    compileSdk = 36
    defaultConfig {
        applicationId = firebasePackageName
        minSdk = 26
        targetSdk = 36
        versionCode = 5
        versionName = "1.1.3"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        buildConfigField("String", "BACKEND_URL", quote(local.getProperty("backend.url", "")))
        buildConfigField("String", "FIREBASE_APP_ID", quote(fbString("appId")))
        buildConfigField("String", "FIREBASE_API_KEY", quote(fbString("apiKey")))
        buildConfigField("String", "FIREBASE_PROJECT_ID", quote(fbString("projectId")))
        buildConfigField("String", "GOOGLE_WEB_CLIENT_ID", quote(local.getProperty("google.webClientId", fbString("webId"))))
    }
    buildTypes {
        debug { buildConfigField("String", "BACKEND_URL", quote(local.getProperty("backend.url", "http://127.0.0.1:8000"))) }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { compose = true; buildConfig = true }
    bundle { language { enableSplit = false } }
    packaging { resources.excludes += "/META-INF/{AL2.0,LGPL2.1}" }
    testOptions { unitTests.isReturnDefaultValues = true }
    lint { abortOnError = true }
}
dependencies {
    implementation(platform(libs.compose.bom))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.core:core-splashscreen:1.0.1")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.0")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.0")
    implementation("androidx.navigation:navigation-compose:2.8.9")
    implementation("androidx.datastore:datastore-preferences:1.1.4")
    implementation("androidx.room:room-runtime:2.7.1")
    implementation("androidx.room:room-ktx:2.7.1")
    ksp("androidx.room:room-compiler:2.7.1")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.8.1")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-play-services:1.10.2")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.google.firebase:firebase-auth:23.2.0")
    implementation("androidx.credentials:credentials:1.5.0")
    implementation("androidx.credentials:credentials-play-services-auth:1.5.0")
    implementation("com.google.android.libraries.identity.googleid:googleid:1.1.1")
    implementation(libs.livekit)
    debugImplementation("androidx.compose.ui:ui-tooling")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.10.2")
    androidTestImplementation(platform(libs.compose.bom))
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
