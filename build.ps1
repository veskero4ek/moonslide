[CmdletBinding()]
param(
    [string]$Python,
    [string]$InnoCompiler
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$work = Join-Path $root '.build'
$tools = Join-Path $work 'tools'
$dist = Join-Path $root 'dist'

function Invoke-BuildTool {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable exited with code $LASTEXITCODE."
    }
}

function Get-VerifiedInstaller {
    param([string]$Url, [string]$Destination, [string]$Sha256, [string]$Signer)
    if (-not (Test-Path -LiteralPath $Destination)) {
        Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Destination
    }
    $digest = (Get-FileHash -LiteralPath $Destination -Algorithm SHA256).Hash
    $signature = Get-AuthenticodeSignature -FilePath $Destination
    if ($digest -ne $Sha256 -or $signature.Status -ne 'Valid' -or
        $signature.SignerCertificate.Subject -notmatch $Signer) {
        throw "The hash or publisher signature could not be verified for $Destination."
    }
}

New-Item -ItemType Directory -Force -Path $tools | Out-Null
if (-not $Python) {
    $launcher = Get-Command 'py.exe' -ErrorAction SilentlyContinue
    if (-not $launcher) { throw 'CPython 3.15.2 x64 is required on the build machine. Pass its path with -Python.' }
    $Python = & $launcher.Source -3.15 -c 'import sys; print(sys.executable)'
    if ($LASTEXITCODE -ne 0 -or -not $Python) { throw 'CPython 3.15 was not found. Pass its path with -Python.' }
}
Invoke-BuildTool $Python @('-c', "import platform,sys; assert sys.version_info[:3] == (3,15,2) and platform.machine().lower() == 'amd64', 'Use CPython 3.15.2 x64 for this release'")

$environment = Join-Path $work 'release-venv'
$buildPython = Join-Path $environment 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $buildPython)) {
    Invoke-BuildTool $Python @('-m', 'venv', $environment)
}
Invoke-BuildTool $buildPython @('-m', 'pip', 'install', '--disable-pip-version-check', '--only-binary=:all:', '-r', (Join-Path $root 'requirements-build.txt'))
$env:PYINSTALLER_CONFIG_DIR = Join-Path $work 'pyinstaller-cache'
Invoke-BuildTool $buildPython @('-m', 'PyInstaller', '--noconfirm', '--clean', '--distpath', $dist,
    '--workpath', (Join-Path $work 'pyinstaller'), (Join-Path $root 'MoonSlide.spec'))

Get-VerifiedInstaller 'https://github.com/namazso/PawnIO.Setup/releases/download/2.2.0/PawnIO_setup.exe' `
    (Join-Path $tools 'PawnIO_setup.exe') '1F519A22E47187F70A1379A48CA604981C4FCF694F4E65B734AAA74A9FBA3032' 'CN=namazso\.eu'

Get-VerifiedInstaller 'https://download.microsoft.com/download/f/3/a/f3a6af84-da23-40a5-8d1c-49cc10c8e76f/NDP48-x86-x64-AllOS-ENU.exe' `
    (Join-Path $tools 'NDP48-x86-x64-AllOS-ENU.exe') '0A3A390C47E639D0F7FC65B21195FEE6B7F65B066F80F70C60FAB191D14B7E40' 'CN=Microsoft Corporation'

$bundle = Join-Path $dist 'MoonSlide'
$manifest = Join-Path $tools 'bundle-files.txt'
$entries = @(Get-ChildItem -LiteralPath $bundle -File -Recurse |
    ForEach-Object { $_.FullName.Substring($bundle.Length + 1) } | Sort-Object)
[IO.File]::WriteAllLines($manifest, [string[]]$entries, [Text.UTF8Encoding]::new($true))

if (-not $InnoCompiler) {
    $directory = Join-Path $tools 'InnoSetup'
    $InnoCompiler = Join-Path $directory 'ISCC.exe'
    if (-not (Test-Path -LiteralPath $InnoCompiler)) {
        $setup = Join-Path $tools 'innosetup-6.7.4.exe'
        Get-VerifiedInstaller 'https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe' `
            $setup 'A549929319F9120716677C685535CA4671E4B937B5FDC87E2585F32D8EB30E8C' 'Pyrsys B\.V\.'
        $process = Start-Process -FilePath $setup -ArgumentList @('/PORTABLE=1', '/VERYSILENT',
            '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER', ('/DIR="{0}"' -f $directory)) `
            -WindowStyle Hidden -Wait -PassThru
        if ($process.ExitCode -ne 0) { throw "Inno Setup provisioning exited with code $($process.ExitCode)." }
    }
}
Invoke-BuildTool $InnoCompiler @((Join-Path $root 'MoonSlide.iss'))

Get-Item -LiteralPath @((Join-Path $dist 'MoonSlide\MoonSlide.exe'), (Join-Path $dist 'installer\MoonSlide_Setup.exe')) |
    Select-Object FullName, Length
