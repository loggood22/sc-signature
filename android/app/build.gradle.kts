plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
}

// Shared files are used in place, never copied into the repository:
//   ../shared/themes.json, ../shared/protocol/*.json   (one source for iOS and Android)
//   ../ios/SCSignature/Fonts/Quicksand-Variable.ttf     (OFL font of the Gatac theme)
//   ../ios/FankitBundle/fankit/{made-by-the-community.png, manufacturers/*.png}  (owner's RSI Fankit, optional)
// They are synced into build/ before every build and packed as assets.
val scsigRoot = rootProject.projectDir.parentFile
val generatedAssets = layout.buildDirectory.dir("generated/scsig-assets")

val syncSharedAssets by tasks.registering(Sync::class) {
    into(generatedAssets)
    from(File(scsigRoot, "shared")) {
        include("themes.json", "protocol/*.json", "scmdb/**/*.json", "scmdb/**/*.md")
    }
    from(File(scsigRoot, "ios/SCSignature/Fonts")) {
        include("*.ttf", "OFL-*.txt")
        into("fonts")
    }
    // Fankit: files are copied byte for byte (no recolouring, resizing or effects). Missing folder = text fallback.
    from(File(scsigRoot, "ios/FankitBundle/fankit")) {
        if (File(scsigRoot, "ios/FankitBundle/fankit/made-by-the-community.png").isFile) {
            include("made-by-the-community.png", "manufacturers/*.png", "*.pdf")
        } else {
            exclude("**/*")
        }
        into("fankit")
    }
}

android {
    namespace = "com.minitools.scsignature"
    compileSdk = 36
    buildToolsVersion = "34.0.0"

    defaultConfig {
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        applicationId = "com.minitools.scsignature"
        minSdk = 26
        targetSdk = 36
        versionCode = 47
        versionName = "0.9.2"
    }

    // Release signing: the key lives outside the repository (~/Projects/MiniTools/sc-signature-keys/), its password in
    // the Mac's Keychain; the build gets both from the environment (tools/build_apk.sh), nothing is written here.
    signingConfigs {
        create("release") {
            val ks = System.getenv("SCSIG_KEYSTORE")
            if (ks != null) {
                storeFile = file(ks)
                storePassword = System.getenv("SCSIG_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("SCSIG_KEY_ALIAS") ?: "scsig"
                keyPassword = System.getenv("SCSIG_KEYSTORE_PASSWORD")
            }
        }
    }

    buildTypes {
        // Debug (demo tour / page shots) installs NEXT TO the release app: another package, so the owner's paired
        // release install is never replaced or wiped to make screenshots (29.11).
        debug {
            applicationIdSuffix = ".demo"
        }
        release {
            isMinifyEnabled = false
            if (System.getenv("SCSIG_KEYSTORE") != null) signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    sourceSets["main"].assets.srcDir(generatedAssets)

    testOptions {
        unitTests.all {
            // the compatibility test decodes the very sample files the PC code writes
            it.systemProperty("scsig.shared", File(scsigRoot, "shared").absolutePath)
        }
    }
}

tasks.named("preBuild") { dependsOn(syncSharedAssets) }

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.10.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.7.3")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")

    testImplementation("junit:junit:4.13.2")
    androidTestImplementation(composeBom)
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
