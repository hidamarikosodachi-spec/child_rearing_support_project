#!/usr/bin/env bash
# 20:00 の自動実行（systemd --user の hidamari-daily.timer から呼ばれる）。指示は docs/ops/auto_daily_prompt.md。
set -u
cd /home/saki/child_rearing_support_project || exit 1
export PATH="$HOME/.nvm/versions/node/v24.21.0/bin:$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
export LD_LIBRARY_PATH="$HOME/.local/opt/libs/extracted/usr/lib/x86_64-linux-gnu"
mkdir -p .auth
LOG=.auth/auto_daily.log
LOCK=.auth/auto_daily.lock
exec 9>"$LOCK"; flock -n 9 || { echo "$(date -Is) すでに実行中のため中止" >>"$LOG"; exit 0; }
PROMPT="${AUTO_DAILY_PROMPT:-今日は $(date +%F) です。docs/ops/auto_daily_prompt.md を読み、そのとおりに本日のタスクを行ってください。}"
echo "$(date -Is) 開始" >>"$LOG"
timeout 3h claude -p "$PROMPT" --permission-mode auto >>"$LOG" 2>&1
echo "$(date -Is) 終了 code=$?" >>"$LOG"
