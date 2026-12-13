#!/bin/sh
set -eu

root_dir=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
if [ "${1:-}" = jetson ]; then
    shift
fi
action=${1:-start}

usage() {
    printf '%s\n' '사용법: web/run.sh [start|stop|status]'
}

if [ "$#" -gt 1 ]; then
    usage >&2
    exit 2
fi

case "$action" in
    start|stop|status) ;;
    *) usage >&2; exit 2 ;;
esac

cd -- "$root_dir/web"
if [ ! -e .env ] && [ "$action" = start ]; then
    (
        set -C
        sed -e "s/^WEB_UID=.*/WEB_UID=$(id -u)/" \
            -e "s/^WEB_GID=.*/WEB_GID=$(id -g)/" .env.example > .env
    )
fi

compose_environment=$(docker compose config --environment)
environment=$(printf '%s\n' "$compose_environment" | awk -F= '$1 == "APP_ENV" {print $2}')
case "$environment" in
    development) project=boodi-web-dev ;;
    test|production) project="boodi-web-$environment" ;;
    *) printf '%s\n' 'APP_ENV를 development, test, production 중 하나로 설정하세요.' >&2; exit 2 ;;
esac

set -- docker compose -p "$project"
case "$action" in
    start)
        "$@" config --quiet
        mkdir -p -- "secrets/$environment/web-auth" "$root_dir/jetson/data/$environment/sqlite"
        exec "$@" up --build --wait --wait-timeout 45 web
        ;;
    stop) exec "$@" stop web game-data ;;
    status) exec "$@" ps --all web game-data ;;
esac
