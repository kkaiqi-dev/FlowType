#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
app="$PWD/.build/FlowType.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
plutil -lint App/Info.plist App/Entitlements.plist
cp App/Info.plist "$app/Contents/"
for lang in en zh-Hans; do
    plutil -lint "App/$lang.lproj/InfoPlist.strings"
    mkdir -p "$app/Contents/Resources/$lang.lproj"
    cp "App/$lang.lproj/InfoPlist.strings" "$app/Contents/Resources/$lang.lproj/"
done
swift Scripts/icon.swift
iconutil -c icns .build/FlowType.iconset -o "$app/Contents/Resources/FlowType.icns"
extra=()
if [[ "${FLOWTYPE_BENCHMARK:-0}" == 1 ]]; then
    extra=(-D FLOWTYPE_BENCHMARK Tests/LatencyRun.swift)
fi
swiftc -swift-version 5 -target arm64-apple-macosx15.0 -O -whole-module-optimization Shared/Sources/FlowTypeCore/*.swift App/*.swift ${extra[@]+"${extra[@]}"} -o "$app/Contents/MacOS/FlowType"
Scripts/sign.sh "$app"
