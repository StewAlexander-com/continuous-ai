# Only refresh links to this installation. Never pin, unpin or restart Explorer.
param(
    [Parameter(Mandatory)][string]$SourceRoot,
    [Parameter(Mandatory)][string]$TargetRoot,
    [switch]$Create,
    [string]$Programs = [Environment]::GetFolderPath('Programs'),
    [string]$Desktop = [Environment]::GetFolderPath('DesktopDirectory'),
    [string]$TaskBar = (Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar')
)

$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
$oldCmd = Join-Path $SourceRoot 'Aida.cmd'
$oldPython = Join-Path $SourceRoot '.venv\Scripts\python.exe'
$oldArgs = '"' + (Join-Path $SourceRoot 'bootstrap.py') + '" web'
$startLink = Join-Path $Programs 'Aida.lnk'
if ($Create) {
    $paths = @($startLink)
} else {
    $paths = foreach ($folder in @($Programs, $Desktop, $TaskBar)) {
        if ($folder -and (Test-Path -LiteralPath $folder -PathType Container)) {
            Get-ChildItem -LiteralPath $folder -Filter 'Aida*.lnk' -File |
                Select-Object -ExpandProperty FullName
        }
    }
}
foreach ($path in $paths) {
    $existing = Test-Path -LiteralPath $path
    if ($existing -and ((Get-Item -LiteralPath $path).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        if ($Create) { throw "A linked file already exists at $path." }
        continue
    }
    $link = $shell.CreateShortcut($path)
    $direct = $link.TargetPath -eq $oldCmd -and !$link.Arguments
    $managed = $link.TargetPath -eq $oldPython -and $link.Arguments -eq $oldArgs
    if ($existing -and !$direct -and !$managed) {
        if ($Create) { throw "Another shortcut already exists at $path." }
        continue
    }
    if (!$existing -and !$Create) { continue }
    if ($direct) {
        $link.TargetPath = Join-Path $TargetRoot 'Aida.cmd'
    } else {
        $link.TargetPath = Join-Path $TargetRoot '.venv\Scripts\python.exe'
        $link.Arguments = '"' + (Join-Path $TargetRoot 'bootstrap.py') + '" web'
    }
    $link.WorkingDirectory = $TargetRoot
    $link.IconLocation = (Join-Path $TargetRoot 'docs\favicon.ico') + ',0'
    $link.Save()
    Write-Host "Updated $path"
}
