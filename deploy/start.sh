#!/bin/sh
# The start command of the container: the desk for one service. $1 is the folder that outlives the container.
# PUTRIGHT_SERVICE names a folder in it, with service.json and the pages. A service that comes with the image is copied there first, because the ledger
# beside it remembers which version of the pages it stands on. Past answers are loaded if past-answers.csv or past-answers.json lies in the same folder.
set -eu
keep=$1
service=${PUTRIGHT_SERVICE:-docker-hub}
pages=$keep/$service

stop() {
  echo "$1" >&2
  exit 1
}

[ -w "$keep" ] || stop "The user $(id -u) of this container cannot write to $keep. Use a volume with a name, such as -v putright:/keep, or give your folder to that user."
if [ ! -e "$pages" ]; then
  [ -d "data/pages/$service" ] || stop "There is no folder $pages. Put the folder of your service there, see \"A service of your own\" in deploy/README.md. With the image come: $(ls data/pages | tr '\n' ' ')"
  rm -rf "$pages.new"
  cp -r "data/pages/$service" "$pages.new" # under another name first, so that a start that was cut short leaves no half of it
  mv "$pages.new" "$pages"
fi
[ -f "$pages/service.json" ] || stop "$pages holds no service.json. The command \"uv run putright new\" makes one, see \"A service of your own\" in deploy/README.md."

set -- --pages "$pages" --db "$keep/ledger.db"
for file in past-answers.csv past-answers.json; do
  if [ -f "$pages/$file" ]; then
    set -- "$@" --answers "$pages/$file"
    break
  fi
done
# shellcheck disable=SC2086  # PUTRIGHT_OPTIONS holds several words
exec uv run --no-sync putright serve --host 0.0.0.0 --port "${PORT:-8080}" "$@" ${PUTRIGHT_OPTIONS:-}
