#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
app="$HOME/Applications/FlowType.app"
codesign --verify --strict --verbose=2 "$app"
codesign -d -r- "$app"
for job in input service review; do
    label="local.flowtype.$job"
    plutil -lint "$HOME/Library/LaunchAgents/$label.plist"
    launchctl print "gui/$(id -u)/$label" | grep -E '^\s*(state =|runs =|pid =|last exit code =|"Hour"|"Minute")'
done
cat "$HOME/.config/flowtype/status.json"
echo
mkdir -p .build
work=$(mktemp -d .build/smoke.XXXXXXXX)
trap 'rm -rf "$work"' EXIT
swiftc -swift-version 5 -target arm64-apple-macosx15.0 Shared/Sources/FlowTypeCore/*.swift App/Settings.swift App/Service.swift Tests/LiveASR.swift -o "$work/test"
# Render to files only, never to the user's speakers.
check_language() {
    say -v "$1" -o "$work/$2.aiff" "$3"
    afconvert -f WAVE -d LEI16@16000 -c 1 "$work/$2.aiff" "$work/$2.wav"
    "$work/test" "$work/$2.wav"
}
check_language Tingting zh '今天下午三点开会。'
check_language Samantha en 'Please review the project notes before the meeting.'
check_language Tingting mix '明天下午三点，跟 Alex 一起 review 这个 API。'
