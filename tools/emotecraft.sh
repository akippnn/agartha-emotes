#!/usr/bin/env bash
# Shows what a new Emotecraft changes for this plugin, and tests the plugin with it.
# Usage: tools/emotecraft.sh [MODRINTH_VERSION_ID]   (default: the newest version for Paper)
set -euo pipefail
cd "$(dirname "$0")/.."
api=https://api.modrinth.com/v2
old=$(sed -n 's/^emotecraft_version=//p' gradle.properties)
new=${1:-$(curl -fsS "$api/project/emotecraft/version?loaders=%5B%22paper%22%5D" | python3 -c 'import json, sys; print(json.load(sys.stdin)[0]["id"])')}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
used=(io.github.kosmx.emotes.api.events.server.ServerEmoteAPI
	'io.github.kosmx.emotes.api.events.server.ServerEmoteEvents' 'io.github.kosmx.emotes.api.events.server.ServerEmoteEvents$EmotePlayEvent'
	'io.github.kosmx.emotes.api.events.server.ServerEmoteEvents$EmoteStopEvent' io.github.kosmx.emotes.server.serializer.UniversalEmoteSerializer
	com.zigythebird.playeranimcore.event.Event com.zigythebird.playeranimcore.animation.Animation
	'com.zigythebird.playeranimcore.animation.Animation$LoopType' com.zigythebird.playeranimcore.animation.ExtraAnimationData)

fetch() { # ID NAME
	curl -fsS "$api/version/$1" > "$work/$2.json"
	curl -fsSL -o "$work/$2.jar" "$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["files"][0]["url"])' "$work/$2.json")"
	unzip -Z1 "$work/$2.jar" | sort > "$work/$2.files"
	for class in "${used[@]}"; do "${JAVA_HOME:+$JAVA_HOME/bin/}javap" -public -cp "$work/$2.jar" "$class" 2>&1 || true; done > "$work/$2.api"
}
fetch "$old" old
fetch "$new" new

python3 - "$work" <<'END'
import json, sys
old, new = (json.load(open(f"{sys.argv[1]}/{n}.json")) for n in ("old", "new"))
print(f"{old['version_number']} -> {new['version_number']}  ({new['date_published'][:10]}, Minecraft {', '.join(new['game_versions'])})")
print("\nTheir notes:\n" + (new.get("changelog") or "none").strip()[:3000])
END
printf '\nFiles in the jar: %s added, %s removed\n' "$(comm -13 "$work/old.files" "$work/new.files" | wc -l | tr -d ' ')" "$(comm -23 "$work/old.files" "$work/new.files" | wc -l | tr -d ' ')"
printf '\nChanges in the parts this plugin uses:\n'
if diff -U0 "$work/old.api" "$work/new.api" | grep -E '^[-+] '; then :; else echo none; fi
printf '\nTests with the new version:\n'
if ./gradlew --no-daemon -q build "-Pemotecraft_version=$new"; then
	echo "passed. To use it, set emotecraft_version=$new in gradle.properties."
else
	echo "FAILED: see above for what is read differently."
	exit 1
fi
