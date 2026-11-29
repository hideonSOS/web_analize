#!/usr/bin/env bash
#
# 自動反映（サーバー側・cron で5分ごとに実行）
#   GitHub に新しいコミットがあれば pull → migrate → collectstatic → restart する。
#   新しいコミットが無ければ何もせず終了する。
#
#   登録（一度だけ）: scripts/SETUP_AUTO_DEPLOY.md 参照
#     */5 * * * * bash /srv/web_analize/scripts/auto_deploy.sh
#
set -u
cd "$(dirname "$0")/.." || exit 1

LOG="logs/auto_deploy.log"
mkdir -p logs

# 二重起動防止（前回の反映が終わっていなければ今回はスキップ）
exec 9>/tmp/web_analize_auto_deploy.lock
flock -n 9 || exit 0

git fetch -q origin || { echo "$(date '+%F %T') [ERROR] git fetch 失敗" >> "$LOG"; exit 1; }
LOCAL=$(git rev-parse HEAD)
REMOTE=$(git rev-parse '@{u}')
[ "$LOCAL" = "$REMOTE" ] && exit 0

deploy() {
    git pull --ff-only || return 1
    # requirements.txt が変わったときだけ pip を回す
    if git diff --name-only "$LOCAL" "$REMOTE" | grep -qx requirements.txt; then
        ./venv/bin/pip install -q -r requirements.txt || return 1
    fi
    ./venv/bin/python manage.py migrate --noinput || return 1
    ./venv/bin/python manage.py collectstatic --noinput || return 1
    sudo -n systemctl restart web_analize.service || return 1
}

{
    echo ""
    echo "===== $(date '+%F %T') ${LOCAL:0:7} -> ${REMOTE:0:7} ====="
    if deploy; then
        echo "----- OK -----"
    else
        echo "----- FAILED -----"
    fi
} >> "$LOG" 2>&1
