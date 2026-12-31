#!/bin/sh
# The .deb in a system that has nothing of the app (.github/workflows/install.yml), as root, with /dist and /packaging of the repository.
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update >/dev/null
began=$(date +%s)
apt-get install -y /dist/*.deb >/tmp/said 2>&1 || { tail -30 /tmp/said; exit 1; }
echo "installed in $(( $(date +%s) - began )) s, $(du -sm /opt/workroom-agent | cut -f1) MB"
touch /tmp/installed
apt-get install -y desktop-file-utils >/dev/null 2>&1
desktop-file-validate /usr/share/applications/workroom-agent.desktop
DISPLAY=:0 workroom-agent --libraries

useradd --create-home someone
cp -r /packaging /tmp/packaging && chmod -R a+rX /tmp/packaging
su someone -c 'set -e; cd
  workroom --version
  /opt/workroom-agent/runtime/python/bin/python3 -I -B /tmp/packaging/smoke.py --root /opt/workroom-agent
  workroom chats
  workroom-agent --quit
  QT_QPA_PLATFORM=offscreen QTWEBENGINE_DISABLE_SANDBOX=1 timeout 120 workroom-agent --smoke-test /tmp/shown --data-dir /tmp/data >/tmp/log 2>&1 || { tail -20 /tmp/log; exit 1; }
  grep -q "\"ready\": true" /tmp/shown/smoke.json || { head -c 900 /tmp/shown/smoke.json; tail -20 /tmp/log; exit 1; }'

workroom --version # by root, who may write there
left="$(find /opt/workroom-agent -newer /tmp/installed -type f)"
[ -z "$left" ] || { echo "written there since: $(echo "$left" | wc -l)"; echo "$left" | head -5; exit 1; }
apt-get remove -y workroom-agent >/dev/null
[ ! -e /opt/workroom-agent ] && [ ! -e /usr/bin/workroom ] && [ ! -L /usr/bin/workroom-agent ]
