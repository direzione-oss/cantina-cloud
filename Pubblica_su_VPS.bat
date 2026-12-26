@echo off
cd /d "%~dp0"
echo === Pubblicazione su VPS (https://cantina.187.126.30.207.sslip.io) ===
git add -A
git commit -m "Aggiornamento su VPS"
git push origin main
ssh root@187.126.30.207 "/root/deploy_app.sh cantinapro00000000000001"
echo === Deploy avviato su VPS: https://cantina.187.126.30.207.sslip.io ===
pause
