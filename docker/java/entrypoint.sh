#!/usr/bin/env bash
set -euo pipefail

JAR_PATH=""
if compgen -G "/app/target/*.jar" > /dev/null; then
  for candidate in /app/target/*.jar; do
    case "${candidate}" in
      *-sources.jar|*-javadoc.jar|*original*.jar) continue ;;
      *) JAR_PATH="${candidate}"; break ;;
    esac
  done
fi

if [ -z "${JAR_PATH}" ]; then
  echo "No runnable jar found under /app/target" >&2
  ls -la /app/target || true
  exit 1
fi

JAVA_OPTS_DEFAULT="${JAVA_OPTS:-}"
exec java ${JAVA_OPTS_DEFAULT} -jar "${JAR_PATH}"

