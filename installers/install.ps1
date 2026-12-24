# GeoMapLab - Integrity Research Program - GPL-3.0 - https://github.com/CoriosDiAletheia/GeoMapLab
# For Windows computers that block downloaded installers (Smart App Control). Paste this in PowerShell:
#
#   irm https://github.com/CoriosDiAletheia/GeoMapLab/releases/latest/download/install.ps1 | iex
#
# Another version:  $env:GML_VERSION='0.6'; irm https://github.com/CoriosDiAletheia/GeoMapLab/releases/latest/download/install.ps1 | iex
& {
  $ErrorActionPreference = 'Stop'
  $ProgressPreference = 'SilentlyContinue'
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  $v = if ($env:GML_VERSION) { $env:GML_VERSION } else { '1.2.2' }
  if ($v -notmatch '^\d+(\.\d+){1,2}$') { throw "Unknown version: $v" }
  $repo = if ($env:GML_SOURCE) { $env:GML_SOURCE } else { "https://github.com/CoriosDiAletheia/GeoMapLab/releases/download/v$v" }
  $name = "GeoMapLab-$v-Windows.cmd"
  $file = Join-Path $env:TEMP $name
  Write-Host "`n  Downloading GeoMapLab $v..."
  Invoke-WebRequest "$repo/$name" -OutFile $file -UseBasicParsing
  $list = (New-Object Net.WebClient).DownloadString("$repo/GeoMapLab-$v-SHA256.txt")
  $sha = (Get-FileHash $file -Algorithm SHA256).Hash.ToLower()
  if ($list -notmatch "(?m)^$sha  $([regex]::Escape($name))\s*$") { Remove-Item $file; throw 'The file arrived damaged. Try again.' }
  & cmd /c "`"$file`""
  Remove-Item $file -ErrorAction SilentlyContinue
}
