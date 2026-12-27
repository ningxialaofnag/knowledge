$ErrorActionPreference='Continue'
$py='C:\kb60\知识中枢-2.0.60\runtime\venv\Scripts\python.exe'
& $py 'C:\kb60\知识中枢-2.0.60\windows\kbctl.py' stop *> '\\Mac\Home\kbwin-2068-gui\kbqa-stop.txt'
Add-Content '\\Mac\Home\kbwin-2068-gui\kbqa-stop.txt' -Value "EXIT=$LASTEXITCODE" -Encoding utf8
