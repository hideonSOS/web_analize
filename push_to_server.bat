@echo off
rem ダブルクリックで GitHub へ push する。サーバーは5分以内に自動反映される。
cd /d %~dp0
git push
echo.
echo 5分以内にサーバーへ自動反映されます。
pause
