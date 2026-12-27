$z = Get-ChildItem 'C:\kb-test\dl' -Filter '*.zip' | Select-Object -First 1
$lines = @()
$lines += ('ZIP_NAME=' + $z.Name)
$lines += ('ZIP_BYTES=' + $z.Length)
$lines += ('ZIP_SHA256=' + (Get-FileHash $z.FullName -Algorithm SHA256).Hash.ToLower())
$app = 'C:\kb-test\app'
$lines += ('EXTRACTED_FILES=' + (Get-ChildItem $app -Recurse -File | Measure-Object).Count)
[System.IO.File]::WriteAllLines('\\Mac\Home\kb-vm-share\win11-2072-zip.txt', [string[]]$lines, [System.Text.Encoding]::UTF8)
Write-Output 'zipcheck done'
