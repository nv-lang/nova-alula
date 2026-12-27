# build-alula.ps1 - builds the program `alula`: target/alula.exe from src/alula.nv, and prints the path of the file.
#
#   powershell -File scripts/build-alula.ps1             build
#   powershell -File scripts/build-alula.ps1 -Test       build, then run the program on the examples (`alula test examples`)
#   powershell -File scripts/build-alula.ps1 -Release -AlulaJs <checkout>   build, test examples and verify the shared profile
#
# It needs Nova Oracle and Clang (see Build and check in README.md): the environment of Nova is set up by its `setup-env.ps1` (NOVA_STD_PATH is set),
# run it with a leading dot in the same console before this script. The script installs nothing and does not change PATH or any setting of the machine:
# the program is one file in target/ (it is not committed; .gitignore).
param(
    [switch]$Test,
    [switch]$Release,
    [string]$AlulaJs
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if ($Release) {
    if (-not $AlulaJs) { throw "-Release requires -AlulaJs <checkout>" }
    $AlulaJs = (Resolve-Path -LiteralPath $AlulaJs).Path
} elseif ($AlulaJs) {
    throw "Use -Release with -AlulaJs"
}
Set-Location -LiteralPath $root

if (-not (Get-Command nova -ErrorAction SilentlyContinue)) {
    Write-Error "nova is not on PATH: dot-source the Nova Oracle setup-env.ps1 first, see Build and check in README.md"
    exit 2
}

# The Oracle of this package is pinned once, in oracle.pin; the build runs on that compiler and no other.
$pin = (Get-Content -LiteralPath (Join-Path $root 'oracle.pin') -Raw).Trim()
$versionLines = @(& nova --version)
if ($LASTEXITCODE -ne 0 -or $versionLines.Count -ne 1) { throw 'Cannot identify Nova compiler' }
$compiler = $versionLines[0].Trim() -creplace '^nova ', ''
if ($compiler -ne $pin) {
    Write-Error "nova $compiler is not the pinned Oracle $pin (oracle.pin): load the environment of the pinned release, see Build and check in README.md"
    exit 2
}

$exe = Join-Path $root 'target/alula.exe'
& nova build src/alula.nv -o $exe --toolchain clang
if ($LASTEXITCODE -ne 0) { Write-Error "nova build failed"; exit $LASTEXITCODE }
if (-not (Test-Path -LiteralPath $exe)) { Write-Error "the build did not leave $exe"; exit 1 }

if ($Test -or $Release) {
    if ([Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT) {
        & python -I probes/process036/lifetime.py $exe
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & python -I probes/process036/windows.py $exe
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & python -I probes/supervisor036/windows.py $exe
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & python -I probes/files036/proof.py $exe
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        $identity = Join-Path $root 'target/file-identity.exe'
        Push-Location -LiteralPath (Join-Path $root 'probes/file_identity')
        try {
            & nova build main.nv -o $identity --toolchain clang
            if ($LASTEXITCODE -ne 0) { throw 'file identity probe build failed' }
        } finally {
            Pop-Location
        }
        & python -I probes/file_identity/proof.py $identity
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    & $exe test (Join-Path $root 'examples')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if ($Release) {
    & python scripts/check-admission-release.py --alula $exe --alula-js $AlulaJs
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Output $exe
