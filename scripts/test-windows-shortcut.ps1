param([string]$Old, [string]$New)
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
$scriptPath = Join-Path $PSScriptRoot 'windows-shortcut.ps1'
# Supply all three directories so a test cannot visit real shortcuts.
$folders = @{Programs = "$New\Programs"; Desktop = "$New\Desktop"; TaskBar = "$New\Pins"}
foreach ($dir in $folders.Values) { New-Item -ItemType Directory -Path $dir | Out-Null }
foreach ($root in @($Old, $New)) {
    New-Item -ItemType Directory -Path "$root\.venv\Scripts" -Force | Out-Null
    New-Item -ItemType File -Path "$root\.venv\Scripts\python.exe", "$root\Aida.cmd" | Out-Null
}
& $scriptPath $Old $Old -Create @folders
$start = "$New\Programs\Aida.lnk"
$pin = "$New\Pins\Aida.lnk"
Copy-Item -LiteralPath $start -Destination $pin
$desktop = "$New\Desktop\Aida - Shortcut.lnk"
$link = $shell.CreateShortcut($desktop)
$link.TargetPath = "$Old\Aida.cmd"
$link.Save()
$other = "$New\Desktop\Aida Other.lnk"
$link = $shell.CreateShortcut($other)
$link.TargetPath = "$Old\Aida.cmd"
$link.Arguments = 'chat'
$link.Save()
& $scriptPath $Old $New @folders
foreach ($path in @($start, $pin, $desktop)) {
    $link = $shell.CreateShortcut($path)
    if ($link.WorkingDirectory -ne $New -or $link.IconLocation -ne "$New\docs\favicon.ico,0") {
        throw "Incorrect shortcut metadata at $path"
    }
    if ($path -eq $desktop) {
        if ($link.TargetPath -ne "$New\Aida.cmd") { throw 'Old command path retained' }
    } elseif ($link.TargetPath -ne "$New\.venv\Scripts\python.exe" -or
              $link.Arguments -ne ('"' + $New + '\bootstrap.py" web')) {
        throw "Incorrect launch target at $path"
    }
}
if ($shell.CreateShortcut($other).TargetPath -ne "$Old\Aida.cmd") { throw 'Custom link modified' }
