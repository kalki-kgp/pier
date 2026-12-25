#!/bin/sh
# Tests for the app's own logic, built from the same sources without the app's main.
set -e
cd "$(dirname "$0")"
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
swiftc -swift-version 5 -enable-bare-slash-regex -parse-as-library -target arm64-apple-macosx26.0 \
    $(ls Sources/*.swift | grep -v App.swift) Tests/*.swift -o "$OUT/tests"
"$OUT/tests"
