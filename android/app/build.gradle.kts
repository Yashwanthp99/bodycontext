import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
}

// Per-machine settings (not committed): API URL and the OAuth web client ID.
val local = Properties().apply {
    val f = rootProject.file("local.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}
fun localProp(name: String, default: String) = (local.getProperty(name) ?: default).replace("\"", "")

// Upload key for Play. The keystore lives outside the project (~/BodyContext-keys/upload.jks) and its password
// is read from the macOS Keychain item "bodycontext-upload-key" (or BODYCONTEXT_KEYSTORE_PASSWORD), only when a
// release is being built. No password is ever stored in the project.
val uploadKeystore = file(System.getenv("BODYCONTEXT_KEYSTORE") ?: "${System.getProperty("user.home")}/BodyContext-keys/upload.jks")
val buildingRelease = gradle.startParameter.taskNames.any { it.contains("Release", ignoreCase = true) }
fun uploadKeyPassword(): String? = System.getenv("BODYCONTEXT_KEYSTORE_PASSWORD") ?: runCatching {
    val p = ProcessBuilder("security", "find-generic-password", "-s", "bodycontext-upload-key", "-w")
        .redirectError(ProcessBuilder.Redirect.DISCARD).start()
    p.inputStream.bufferedReader().readText().trim().takeIf { p.waitFor() == 0 && it.isNotEmpty() }
}.getOrNull()

android {
    namespace = "app.bodycontext"
    compileSdk = 36

    defaultConfig {
        applicationId = "app.bodycontext"
        minSdk = 28
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        buildConfigField("String", "API_URL", "\"${localProp("bodycontext.apiUrl", "https://example.invalid")}\"")
        buildConfigField("String", "WEB_CLIENT_ID", "\"${localProp("bodycontext.webClientId", "")}\"")
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }
    signingConfigs {
        val password = if (buildingRelease && uploadKeystore.exists()) uploadKeyPassword() else null
        if (password != null) create("upload") {
            storeFile = uploadKeystore
            storePassword = password
            keyAlias = "upload"
            keyPassword = password
        }
    }
    buildTypes {
        debug {
            // Debug builds may use the local dev server and its dev sign-in (never in release).
            buildConfigField("String", "API_URL", "\"${localProp("bodycontext.debugApiUrl", "http://10.0.2.2:8090")}\"")
            buildConfigField("boolean", "DEV_LOGIN", "true")
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            buildConfigField("boolean", "DEV_LOGIN", "false")
            signingConfig = signingConfigs.findByName("upload")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2025.02.00")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.activity:activity-compose:1.10.0")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.1")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.8.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    // Camera for nutrition labels
    implementation("androidx.camera:camera-camera2:1.4.1")
    implementation("androidx.camera:camera-lifecycle:1.4.1")
    implementation("androidx.camera:camera-view:1.4.1")
    // Google sign-in and Google Health consent
    implementation("androidx.credentials:credentials:1.5.0")
    implementation("androidx.credentials:credentials-play-services-auth:1.5.0")
    implementation("com.google.android.libraries.identity.googleid:googleid:1.1.1")
    implementation("com.google.android.gms:play-services-auth:21.3.0")
    debugImplementation("androidx.compose.ui:ui-tooling")
    testImplementation("junit:junit:4.13.2")
}
