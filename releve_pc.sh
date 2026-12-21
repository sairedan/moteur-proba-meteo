#!/bin/sh
# Relevé fait depuis le PC quand GitHub est refusé par Open-Meteo : même code, résultat envoyé dans track/.
cd "$(dirname "$0")" || exit 1
git pull -q --rebase || exit 1
(cd src && PYTHONIOENCODING=utf-8 ../.venv/Scripts/python publish_site.py) || exit 1
PYTHONIOENCODING=utf-8 .venv/Scripts/python predict_cloud.py > results/cloud.tmp 2>/dev/null && mv results/cloud.tmp results/cloud.json
rm -f results/cloud.tmp
git add track results/cloud.json
git diff --cached --quiet && { echo "rien de nouveau"; exit 0; }
git commit -q -m "Relevé depuis le PC (Open-Meteo refuse les serveurs GitHub)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" && timeout 60 git push -q && git log -1 --stat --format='%h %s'
