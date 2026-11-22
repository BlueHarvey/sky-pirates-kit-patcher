# Builds the Windows release programs into target\dist\release without the
# builder's folders inside them. Rust keeps source paths for panic messages;
# this remaps the cargo home (dependency sources) to "cargo" and this
# repository to "patcher", then checks that neither folder remains.
#
#   pwsh tools/build-release.ps1
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$cargoHome = if ($env:CARGO_HOME) { $env:CARGO_HOME } else { Join-Path $env:USERPROFILE '.cargo' }
$sep = [char]0x1f
$env:CARGO_ENCODED_RUSTFLAGS = "--remap-path-prefix=$cargoHome=cargo$sep--remap-path-prefix=$root=patcher"
$env:CARGO_TARGET_DIR = Join-Path $root 'target\dist'
Push-Location $root
try {
    cargo build --locked --release -p spk-patcher-cli -p spk-patcher-gui
    if ($LASTEXITCODE) { throw "cargo build failed" }
} finally {
    Pop-Location
}
$out = Join-Path $env:CARGO_TARGET_DIR 'release'
foreach ($exe in 'sky-pirates-kit-patcher-cli.exe', 'sky-pirates-kit-patcher.exe') {
    $text = [System.Text.Encoding]::Latin1.GetString([System.IO.File]::ReadAllBytes((Join-Path $out $exe)))
    foreach ($folder in $env:USERPROFILE, $root) {
        if ($text.IndexOf($folder, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
            throw "$exe still contains a build folder path"
        }
    }
    Write-Output "$exe ok: no build folder paths"
}
