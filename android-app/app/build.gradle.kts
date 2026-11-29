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
        versionCode = 1
        versionName = "1.0"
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
            out.writeBytes(java.util.Base64.getDecoder().decode(b64.readText()))
        }
    }
}
tasks.named("preBuild") { dependsOn("decodeIcons") }
