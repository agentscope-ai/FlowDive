#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
# A pinned signing identity must never silently fall back to an ad hoc signature.
pin="$HOME/Library/Application Support/FlowDive/signing-identity"
identity=${FLOWDIVE_SIGN_IDENTITY:-}
if [[ -z "$identity" && -f "$pin" ]]; then
    identity=$(cat "$pin")
    [[ "$identity" =~ ^[a-fA-F0-9]{40}$ ]] || { echo "Invalid identity in $pin" >&2; exit 1; }
fi
# SwiftPM can record the deployment target as the SDK, disabling the new system appearance.
sdk=$(xcrun --sdk macosx --show-sdk-version)
minimum=$(plutil -extract LSMinimumSystemVersion raw -o - Info.plist)
swift build -c release -Xlinker -platform_version -Xlinker macos -Xlinker "$minimum" -Xlinker "$sdk"
app=.build/FlowDive.app
mkdir -p "$app/Contents/MacOS"
cp Info.plist "$app/Contents/"
cp "$(swift build -c release --show-bin-path)/FlowDive" "$app/Contents/MacOS/"
codesign --force --sign "${identity:--}" --timestamp=none "$app"
codesign --verify --strict "$app"
