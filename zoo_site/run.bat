@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m pip install -q -r requirements.txt
python create_db.py
start "" http://127.0.0.1:5000
python app.py
pause
