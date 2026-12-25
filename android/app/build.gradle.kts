import groovy.json.JsonSlurper
import java.io.File
import java.net.URI
import org.gradle.api.DefaultTask
import org.gradle.api.file.DirectoryProperty
import org.gradle.api.file.RegularFileProperty
import org.gradle.api.tasks.InputFile
import org.gradle.api.tasks.OutputDirectory
import org.gradle.api.tasks.TaskAction

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.compose.compiler)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.ksp)
    alias(libs.plugins.hilt)
    // Optional official Firebase plugin when updating dependency locks online:
    // id("com.google.gms.google-services") version "4.4.3"
}

abstract class GenerateFirebaseValuesTask : DefaultTask() {
    @get:InputFile
    abstract val googleServicesJson: RegularFileProperty

    @get:OutputDirectory
    abstract val outputDir: DirectoryProperty

    @TaskAction
    fun generate() {
        val input = googleServicesJson.get().asFile
        val valuesDir = File(outputDir.get().asFile, "values")
        valuesDir.mkdirs()
        val outFile = File(valuesDir, "google_services.xml")
        if (!input.exists()) {
            outFile.writeText("<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<resources />\n")
            return
        }
        @Suppress("UNCHECKED_CAST")
        val root = JsonSlurper().parse(input) as Map<String, Any?>
        @Suppress("UNCHECKED_CAST")
        val projectInfo = root["project_info"] as? Map<String, Any?> ?: error("Missing project_info")
        @Suppress("UNCHECKED_CAST")
        val clients = root["client"] as? List<Map<String, Any?>> ?: error("Missing client list")
        val pkg = "dev.risecircle.shell"
        val client = clients.firstOrNull {
            @Suppress("UNCHECKED_CAST")
            val info = it["client_info"] as? Map<String, Any?>
            @Suppress("UNCHECKED_CAST")
            val androidInfo = info?.get("android_client_info") as? Map<String, Any?>
            androidInfo?.get("package_name") == pkg
        } ?: clients.firstOrNull() ?: error("No Android client found in google-services.json")
        @Suppress("UNCHECKED_CAST")
        val clientInfo = client["client_info"] as Map<String, Any?>
        @Suppress("UNCHECKED_CAST")
        val apiKeys = client["api_key"] as? List<Map<String, Any?>> ?: emptyList()
        val appId = clientInfo["mobilesdk_app_id"]?.toString().orEmpty()
        val apiKey = apiKeys.firstOrNull()?.get("current_key")?.toString().orEmpty()
        val senderId = projectInfo["project_number"]?.toString().orEmpty()
        val projectId = projectInfo["project_id"]?.toString().orEmpty()
        val bucket = projectInfo["storage_bucket"]?.toString().orEmpty()
        fun esc(s: String) = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        outFile.writeText(
            buildString {
                appendLine("<?xml version=\"1.0\" encoding=\"utf-8\"?>")
                appendLine("<resources>")
                if (appId.isNotEmpty()) appendLine("    <string name=\"google_app_id\" translatable=\"false\">${esc(appId)}</string>")
                if (senderId.isNotEmpty()) appendLine("    <string name=\"gcm_defaultSenderId\" translatable=\"false\">${esc(senderId)}</string>")
                if (apiKey.isNotEmpty()) appendLine("    <string name=\"google_api_key\" translatable=\"false\">${esc(apiKey)}</string>")
                if (projectId.isNotEmpty()) appendLine("    <string name=\"project_id\" translatable=\"false\">${esc(projectId)}</string>")
                if (bucket.isNotEmpty()) appendLine("    <string name=\"google_storage_bucket\" translatable=\"false\">${esc(bucket)}</string>")
                appendLine("</resources>")
            }
        )
    }
}

val riseKeystorePath = providers.gradleProperty("rise.keystorePath")
    .orElse(providers.environmentVariable("RISE_KEYSTORE_PATH")).orNull
val riseKeystorePassword = providers.gradleProperty("rise.keystorePassword")
    .orElse(providers.environmentVariable("RISE_KEYSTORE_PASSWORD")).orNull
val riseKeyAlias = providers.gradleProperty("rise.keyAlias")
    .orElse(providers.environmentVariable("RISE_KEY_ALIAS")).orNull
val riseKeyPassword = providers.gradleProperty("rise.keyPassword")
    .orElse(providers.environmentVariable("RISE_KEY_PASSWORD")).orNull
val releaseOrigin = providers.gradleProperty("rise.releaseOrigin")
    .orElse(providers.environmentVariable("RISE_RELEASE_ORIGIN"))
    .orElse("https://api.example.invalid").get()
val releaseProofHosts = providers.gradleProperty("rise.proofUploadHosts")
    .orElse(providers.environmentVariable("RISE_PROOF_UPLOAD_HOSTS"))
    .orElse("*.r2.cloudflarestorage.com,*.amazonaws.com").get()

android {
    namespace = "dev.risecircle.shell"
    compileSdk = libs.versions.compileSdk.get().toInt()
    buildToolsVersion = libs.versions.buildTools.get()

    defaultConfig {
        applicationId = "dev.risecircle.shell"
        minSdk = libs.versions.minSdk.get().toInt()
        targetSdk = libs.versions.targetSdk.get().toInt()
        versionCode = 1
        versionName = "0.1.0-stage"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        if (!riseKeystorePath.isNullOrBlank() && File(riseKeystorePath).exists()) {
            create("release") {
                storeFile = File(riseKeystorePath)
                storePassword = riseKeystorePassword
                keyAlias = riseKeyAlias
                keyPassword = riseKeyPassword
            }
        }
    }

    sourceSets["androidTest"].assets.srcDir("schemas")
    buildFeatures {
        compose = true
        buildConfig = true
    }

    buildTypes {
        named("debug") {
            // Optional public DER certificate for the isolated local proof provider only.
            val apiCert = providers.gradleProperty("rise.debugApiCert").orElse("").get()
            if (apiCert.isNotEmpty()) applicationIdSuffix = ".local"
            require(apiCert.matches(Regex("[A-Za-z0-9+/]{0,8192}={0,2}")))
            buildConfigField("String", "API_CERT", "\"$apiCert\"")
            val proofCert = providers.gradleProperty("rise.debugProofCert").orElse("").get()
            require(proofCert.matches(Regex("[A-Za-z0-9+/]{0,8192}={0,2}")))
            buildConfigField("String", "PROOF_CERT", "\"$proofCert\"")
            val origin = providers.gradleProperty("rise.debugOrigin")
                .orElse("https://127.0.0.1:8443").get()
            require(origin.matches(Regex("https://[A-Za-z0-9.-]+(:[0-9]{1,5})?/?"))) {
                "rise.debugOrigin must be an HTTPS host with optional port only"
            }
            val parsed = URI(origin)
            require(parsed.host != null && (parsed.port == -1 || parsed.port in 1..65535))
            buildConfigField("String", "API_ORIGIN", "\"$origin\"")
            buildConfigField("String", "PROOF_UPLOAD_HOSTS", "\"\"")
        }
        named("release") {
            isDebuggable = false
            isMinifyEnabled = false
            require(releaseOrigin.matches(Regex("https://[A-Za-z0-9.-]+(:[0-9]{1,5})?/?"))) {
                "rise.releaseOrigin must be an HTTPS host with optional port only"
            }
            val parsedRelease = URI(releaseOrigin)
            require(
                parsedRelease.host != null &&
                    parsedRelease.host !in setOf("127.0.0.1", "localhost") &&
                    (parsedRelease.port == -1 || parsedRelease.port in 1..65535)
            ) { "rise.releaseOrigin must not target loopback" }
            require(releaseProofHosts.matches(Regex("[A-Za-z0-9.*,_-]{0,512}"))) {
                "rise.proofUploadHosts must be a comma-separated host/wildcard list"
            }
            buildConfigField("String", "API_CERT", "\"\"")
            buildConfigField("String", "PROOF_CERT", "\"\"")
            buildConfigField("String", "API_ORIGIN", "\"$releaseOrigin\"")
            buildConfigField("String", "PROOF_UPLOAD_HOSTS", "\"$releaseProofHosts\"")
            signingConfigs.findByName("release")?.let { signingConfig = it }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.toVersion(libs.versions.java.get())
        targetCompatibility = JavaVersion.toVersion(libs.versions.java.get())
    }
    lint { abortOnError = true }
    testOptions { unitTests.isReturnDefaultValues = true }
}

val firebaseJsonFile = layout.projectDirectory.file("google-services.json")
val generateFirebaseValues = tasks.register<GenerateFirebaseValuesTask>("generateFirebaseValues") {
    googleServicesJson.set(firebaseJsonFile)
    onlyIf { firebaseJsonFile.asFile.exists() }
}

androidComponents {
    onVariants { variant ->
        if (firebaseJsonFile.asFile.exists()) {
            variant.sources.res?.addGeneratedSourceDirectory(
                generateFirebaseValues,
                GenerateFirebaseValuesTask::outputDir
            )
        }
    }
}

tasks.matching { it.name in setOf("assembleRelease", "bundleRelease") }.configureEach {
    doFirst {
        require(!releaseOrigin.endsWith(".invalid") && !releaseOrigin.endsWith(".invalid/")) {
            "Set -Prise.releaseOrigin=https://<your-api-host> (or RISE_RELEASE_ORIGIN) before building release APK"
        }
    }
}

dependencyLocking { lockAllConfigurations() }

ksp { arg("room.schemaLocation", file("schemas").absolutePath) }

tasks.withType<Test>().configureEach {
    val fixtures = rootProject.file("../contracts")
    inputs.dir(fixtures)
    systemProperty("rise.contracts", fixtures.absolutePath)
}

dependencies {
    implementation(libs.retrofit.core)
    implementation(libs.retrofit.json)
    implementation(libs.okhttp)
    implementation(libs.wire.json)
    implementation(libs.room.runtime)
    ksp(libs.room.compiler)
    implementation(libs.datastore)
    implementation(libs.work.runtime)
    implementation(libs.work.hilt)
    ksp(libs.work.compiler)
    testImplementation(libs.mockwebserver)
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.material)
    implementation(libs.compose.foundation)
    implementation(libs.activity)
    implementation(libs.lifecycle.runtime)
    implementation(libs.lifecycle.model)
    implementation(libs.lifecycle.state)
    implementation(libs.navigation)
    implementation(libs.serialization)
    implementation(libs.coroutines.android)
    implementation(libs.hilt.runtime)
    implementation(libs.hilt.compose)
    ksp(libs.hilt.compiler)
    implementation(platform(libs.firebase.bom))
    implementation(libs.firebase.messaging)
    debugImplementation(libs.leakcanary)

    testImplementation(libs.junit)
    testImplementation(libs.turbine)
    testImplementation(libs.coroutines.test)
    androidTestImplementation(platform(libs.compose.bom))
    androidTestImplementation(libs.compose.tests)
    // API 37's lock-free MessageQueue requires Espresso 3.7+ for idle detection.
    androidTestImplementation(libs.espresso.core)
    androidTestImplementation(libs.runner)
    androidTestImplementation(libs.ext.junit)
}
