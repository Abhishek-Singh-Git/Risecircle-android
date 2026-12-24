import java.net.URI

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.compose.compiler)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.ksp)
    alias(libs.plugins.hilt)
}

android {
    namespace = "dev.risecircle.shell"
    compileSdk = libs.versions.compileSdk.get().toInt()
    buildToolsVersion = libs.versions.buildTools.get()

    defaultConfig {
        applicationId = "dev.risecircle.shell"
        minSdk = libs.versions.minSdk.get().toInt()
        targetSdk = libs.versions.targetSdk.get().toInt()
        versionCode = 1
        versionName = "0.0.1-dev"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    sourceSets["androidTest"].assets.srcDir("schemas")
    buildFeatures {
        compose = true
        buildConfig = true
    }

    buildTypes.named("debug") {
        // Optional public DER certificate for the isolated local proof provider only.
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
    }
    compileOptions {
        sourceCompatibility = JavaVersion.toVersion(libs.versions.java.get())
        targetCompatibility = JavaVersion.toVersion(libs.versions.java.get())
    }
    lint { abortOnError = true }
    testOptions { unitTests.isReturnDefaultValues = true }
}

// A diagnostic APK must never be eligible for distribution.
androidComponents.beforeVariants(androidComponents.selector().withBuildType("release")) {
    it.enable = false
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
