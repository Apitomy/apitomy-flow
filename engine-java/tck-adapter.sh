#!/usr/bin/env bash
# Launches the Java TCK adapter (JSON Lines on stdin/stdout).
#
# Prepare once (Maven output goes to stderr, never to the protocol stream):
#   engine-java/tck-adapter.sh --prepare
# Then configure the runner with: "command": ["engine-java/tck-adapter.sh"], "cwd": "."
set -euo pipefail

dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
classpathFile="$dir/target/tck-classpath.txt"

if [[ "${1:-}" == "--prepare" ]]; then
    "$dir/mvnw" -B -q -f "$dir/pom.xml" test-compile \
        org.apache.maven.plugins:maven-dependency-plugin:3.8.1:build-classpath \
        -Dmdep.includeScope=test -Dmdep.outputFile="$classpathFile" 1>&2
    exit 0
fi

if [[ ! -f "$classpathFile" || ! -d "$dir/target/test-classes/io/apitomy/flow/tck" ]]; then
    echo "Java TCK adapter is not prepared; run: engine-java/tck-adapter.sh --prepare" >&2
    exit 2
fi

revision="$(git -C "$dir" rev-parse HEAD 2>/dev/null || echo unknown)"
exec java -Dtck.revision="$revision" \
    -cp "$dir/target/test-classes:$dir/target/classes:$(cat "$classpathFile")" \
    io.apitomy.flow.tck.TckAdapterMain
