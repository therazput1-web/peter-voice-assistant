import java.util.Base64

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.peter.voiceassistant"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.peter.voiceassistant"
        minSdk = 26
        targetSdk = 34
        versionCode = 4
        versionName = "4.0.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}

// No third-party libraries: framework classes only (see MainActivity).
// That keeps the APK small and the build free of library downloads.
// Two exceptions, both for APK v2 (v3.7.0, B6/B7):
// - ONNX Runtime Android: the "Hey Peter" wake-word detector runs
//   the shipped openWakeWord models on-device with it. The manual
//   pipeline (tools/build-manual.sh) downloads the same AAR and dexes
//   it, so both build paths ship the same detector.
// - ML Kit Text Recognition v2 (Latin + Devanagari, bundled models):
//   on-device photo OCR. It is called only through reflection
//   (MlKitOcr.kt), so the manual pipeline — which cannot merge AAR
//   manifests or resolve Play Services transitively — still builds
//   without it and reports OCR as unavailable instead of crashing.
dependencies {
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.20.0")
    implementation("com.google.mlkit:text-recognition:16.0.1")
    implementation("com.google.mlkit:text-recognition-devanagari:16.0.1")
    // Phase 5 (1D.4): unit tests for the pure-Kotlin classes
    // (AccessibilityPolicy, DashboardViewModel, JsonMini, StatusPayload,
    // PeterClient status parsing). The app itself stays framework-only.
    testImplementation("junit:junit:4.13.2")
}

// The launcher icons ship as base64 text (src/main/res-icons/*.b64)
// because the GitHub snapshot push carries text files only. Decode
// them into res/mipmap-*/ before resources merge. Idempotent.
tasks.register("decodeIcons") {
    doLast {
        val iconsDir = file("src/main/res-icons")
        val resDir = file("src/main/res")
        iconsDir.walkTopDown().filter { it.isFile && it.name.endsWith(".b64") }.forEach { b64 ->
            val rel = b64.relativeTo(iconsDir).path.removeSuffix(".b64")
            val out = resDir.resolve(rel)
            out.parentFile.mkdirs()
            out.writeBytes(Base64.getDecoder().decode(b64.readText()))
        }
    }
}
tasks.named("preBuild") { dependsOn("decodeIcons") }

// The wake-word ONNX models ship the same way (src/main/assets-b64/):
// melspectrogram + embedding (openWakeWord's shared models) +
// hey-peter (the trained classifier, also in models/ at repo root).
// Decoded into src/main/assets/ before the build; the .onnx files
// are gitignored build artifacts, never committed.
tasks.register("decodeWakewordModels") {
    doLast {
        val b64Dir = file("src/main/assets-b64")
        val assetsDir = file("src/main/assets")
        assetsDir.mkdirs()
        b64Dir.walkTopDown().filter { it.isFile && it.name.endsWith(".b64") }.forEach { b64 ->
            val out = assetsDir.resolve(b64.name.removeSuffix(".b64"))
            // MIME decoder: hey-peter.onnx.b64 is line-wrapped (76 cols);
            // the basic decoder rejects the newlines ("Illegal base64 character a" = 0x0A).
            out.writeBytes(Base64.getMimeDecoder().decode(b64.readText()))
        }
    }
}
tasks.named("preBuild") { dependsOn("decodeWakewordModels") }
