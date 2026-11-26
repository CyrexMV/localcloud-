#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
SDK="${ANDROID_HOME:-/opt/android-sdk}"
BUILD_TOOLS="$SDK/build-tools/35.0.0"
PLATFORM="$SDK/platforms/android-35/android.jar"

SRC_DIR="$APP_DIR/app/src/main/java"
RES_DIR="$APP_DIR/app/src/main/res"
MANIFEST="$APP_DIR/app/src/main/AndroidManifest.xml"
OUT_DIR="$APP_DIR/build"
APK_OUT="$APP_DIR/../LocalCloud-Tablet.apk"

rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR/res_compiled" "$OUT_DIR/gen" "$OUT_DIR/classes" "$OUT_DIR/dex"

echo "[1/6] Compiling resources with aapt2..."
"$BUILD_TOOLS/aapt2" compile --dir "$RES_DIR" -o "$OUT_DIR/res_compiled/res.zip"

echo "[2/6] Linking resources & generating R.java..."
"$BUILD_TOOLS/aapt2" link \
  -I "$PLATFORM" \
  --manifest "$MANIFEST" \
  --java "$OUT_DIR/gen" \
  -o "$OUT_DIR/unaligned.apk" \
  "$OUT_DIR/res_compiled/res.zip"

echo "[3/6] Compiling Java sources..."
javac -source 11 -target 11 \
  -classpath "$PLATFORM" \
  -d "$OUT_DIR/classes" \
  "$OUT_DIR/gen/de/localcloud/agent/R.java" \
  "$SRC_DIR"/de/localcloud/agent/*.java

echo "[4/6] Converting bytecode to DEX with d8..."
"$BUILD_TOOLS/d8" \
  --lib "$PLATFORM" \
  --min-api 26 \
  --output "$OUT_DIR/dex" \
  $(find "$OUT_DIR/classes" -name "*.class")

echo "[5/6] Packaging & aligning APK..."
(cd "$OUT_DIR/dex" && zip -q "$OUT_DIR/unaligned.apk" classes.dex)
"$BUILD_TOOLS/zipalign" -f 4 "$OUT_DIR/unaligned.apk" "$OUT_DIR/aligned.apk"

KEYSTORE="$OUT_DIR/debug.keystore"
keytool -genkeypair -v -keystore "$KEYSTORE" \
  -storepass android -keypass android -alias localcloud \
  -keyalg RSA -keysize 2048 -validity 10000 \
  -dname "CN=LocalCloud, OU=Personal, O=LocalCloud, L=Local, S=DE, C=DE" >/dev/null 2>&1

echo "[6/6] Signing APK with apksigner..."
"$BUILD_TOOLS/apksigner" sign \
  --ks "$KEYSTORE" \
  --ks-pass pass:android \
  --key-pass pass:android \
  --ks-key-alias localcloud \
  --out "$APK_OUT" \
  "$OUT_DIR/aligned.apk"

"$BUILD_TOOLS/apksigner" verify "$APK_OUT"
echo "SUCCESS: Built & verified $APK_OUT ($(stat -c%s "$APK_OUT") bytes)"
