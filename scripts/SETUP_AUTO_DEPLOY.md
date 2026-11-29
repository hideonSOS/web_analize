# 自動反映のセットアップ（サーバーで一度だけ）

GitHub に push すると、5分以内にサーバーへ自動反映されるようにする。
以後、サーバーへ SSH して `git pull` 等を打つ必要はなくなる。

## 手順（SSH でサーバーにログインして、上から順に貼り付け）

```bash
# 1. 最新を取得（auto_deploy.sh 自体を取ってくる）
cd /srv/web_analize && git pull

# 2. サービス再起動だけパスワード無しで sudo できるようにする
echo "$USER ALL=(root) NOPASSWD: /usr/bin/systemctl restart web_analize.service" \
  | sudo tee /etc/sudoers.d/web_analize_deploy
sudo chmod 440 /etc/sudoers.d/web_analize_deploy
sudo -n systemctl restart web_analize.service && echo "sudo OK"

# 3. cron に5分ごとの実行を追記（既存の行は残る・重複登録もしない）
( crontab -l 2>/dev/null | grep -v auto_deploy.sh; \
  echo "*/5 * * * * bash /srv/web_analize/scripts/auto_deploy.sh" ) | crontab -
crontab -l
```

## 確認

PC から何か1コミット push して5分待ち、サーバーで:

```bash
tail -20 /srv/web_analize/logs/auto_deploy.log
```

`----- OK -----` が出ていれば完了。`FAILED` の場合はその直前の行が原因。

## 注意

- `systemctl` の場所が `/usr/bin/systemctl` でない場合は手順2のパスを `which systemctl` の結果に直す
- 反映されるのは**コードだけ**。`config.json`・`media/`・DBデータは従来どおり別途
- 初回データ投入が要る変更（`seed_fund_products` など）は自動では走らない。その変更のときだけ手動で
