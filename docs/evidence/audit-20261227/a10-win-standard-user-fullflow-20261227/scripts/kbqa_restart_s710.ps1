$ErrorActionPreference='Continue'
$py='C:\kb60\知识中枢-2.0.60\runtime\venv\Scripts\python.exe'
& $py 'C:\kb60\知识中枢-2.0.60\windows\kbctl.py' restart *> '\\Mac\Home\kbwin-2068-gui\kbqa-restart-s710.txt'
Add-Content '\\Mac\Home\kbwin-2068-gui\kbqa-restart-s710.txt' -Value "EXIT=$LASTEXITCODE" -Encoding utf8
