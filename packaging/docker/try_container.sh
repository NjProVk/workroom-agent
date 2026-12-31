#!/bin/bash
# The image workroom-agent on a build machine: it reaches a model server of the computer around it, keeps its chats, shows the window's page
# to this computer alone, and ends at once when it is told to.
set -eu
python3 - "$PWD/packaging" <<'END' &
import sys
from http.server import ThreadingHTTPServer
sys.path.insert(0, sys.argv[1])
import smoke
ThreadingHTTPServer(("0.0.0.0", 8080), smoke.Model).serve_forever()
END
server=$!
trap 'kill $server; docker logs shown 2>/dev/null | tail -30; docker rm -f shown >/dev/null 2>&1 || true' EXIT
sleep 2
shop="$(mktemp -d)"
chmod 777 "$shop"
set_up='from pathlib import Path; from sim_gui.services.settings import Settings; import sys
Settings(Path("/data/app")).save({"ollama_host": sys.argv[1], "api_provider": "llamacpp", "model": "smoke", "mode": "chat", "language": "en", "setup_done": True, "skills_enabled": False, "persistent_memory": False})'

echo "== found around the container"
docker run --rm --add-host=host.docker.internal:host-gateway --entrypoint python workroom-agent -c \
  'from sim_gui.services import providers; print([(one["name"], one["url"], one["models"]) for one in providers.detect_local()])' | tee found.txt
grep -q "host.docker.internal:8080" found.txt

echo "== a task, and the chats of the volume"
with() { docker run --rm --add-host=host.docker.internal:host-gateway -v "$shop:/work" -v workroom:/data "$@"; }
with --entrypoint python workroom-agent -c "$set_up" http://host.docker.internal:8080/v1
with workroom-agent run "Say hello" | tee said.txt
grep -q "Hello from the smoke test" said.txt
with workroom-agent chats | tee chats.txt
grep -qi "hello" chats.txt

echo "== somebody else's number, as --user gives it"
docker run --rm --user 4321:4321 -v other:/data workroom-agent --version

echo "== a folder of root's can only be read, until the number of its owner is given"
theirs="$(mktemp -d)"
chmod 755 "$theirs"
sudo chown 0:0 "$theirs"
docker run --rm -v "$theirs:/work" workroom-agent --version 2>&1 | tee read.txt
grep -q -- "--user 0:0" read.txt
docker run --rm --user 0:0 -v "$theirs:/work" -v other:/data workroom-agent --version 2>&1 | tee read.txt
if grep -q -- "--user" read.txt; then echo "it is told of where there is nothing to tell"; exit 1; fi

echo "== the page, for this computer alone"
docker run -d --name shown -p 127.0.0.1:8770:8770 -v workroom:/data workroom-agent serve >/dev/null
for second in $(seq 1 40); do curl -fs -o page.html http://127.0.0.1:8770/ && break; sleep 1; done
grep -qi "workroom" page.html
docker logs shown | tee shown.txt
grep -q "http://127.0.0.1:8770/#" shown.txt
if grep -q "ssh -L" shown.txt; then echo "it speaks of SSH"; exit 1; fi
if command -v google-chrome >/dev/null; then  # GitHub's ARM machines have none
  python3 packaging/docker/see_page.py "$(grep -o "http://127.0.0.1:8770/#[^ ]*" shown.txt | head -1)" "Say hello" page.png
fi
began=$(date +%s)
docker stop -t 30 shown >/dev/null
echo "ended in $(( $(date +%s) - began )) s, code $(docker inspect -f '{{.State.ExitCode}}' shown)"
[ $(( $(date +%s) - began )) -lt 25 ]
docker rm shown >/dev/null

echo "== in the network of this computer it stays with this computer"
docker run -d --name shown --network host workroom-agent serve >/dev/null
for second in $(seq 1 40); do curl -fs -o /dev/null http://127.0.0.1:8770/ && break; sleep 1; done
ss -ltnH "sport = :8770" | tee ports.txt
if grep -q "0.0.0.0:8770\|\*:8770" ports.txt; then echo "it is open to the network"; exit 1; fi
grep -q "127.0.0.1:8770" ports.txt
echo "== all of it is as it should be"
