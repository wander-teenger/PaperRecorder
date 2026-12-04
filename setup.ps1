# Run from PowerShell on 64-bit Windows with CPython 3.11 installed.
[CmdletBinding()]
param(
    [string]$Python = 'python',
    [switch]$WithTranslation
)

$ErrorActionPreference = 'Stop'
$framework = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$compiler = Join-Path $framework 'csc.exe'
if (-not (Test-Path -LiteralPath $compiler -PathType Leaf)) {
    throw 'The .NET Framework 4.x compiler was not found. Enable .NET Framework 4.8 on 64-bit Windows.'
}

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable failed with exit code $LASTEXITCODE."
    }
}

$versionCheck = "import struct,sys; sys.exit(0 if sys.implementation.name == 'cpython' and sys.version_info[:2] == (3,11) and struct.calcsize('P') == 8 else 'Use 64-bit CPython 3.11 (pass -Python with its path if needed).')"
Push-Location $PSScriptRoot
try {
    Invoke-Checked $Python @('-c', $versionCheck)
    $venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
        Invoke-Checked $Python @('-m', 'venv', '.venv')
    }
    Invoke-Checked $venvPython @('-c', $versionCheck)
    Invoke-Checked $venvPython @('-m', 'pip', 'install', '--disable-pip-version-check', '-r', 'requirements.txt')
    if ($WithTranslation) {
        Invoke-Checked $venvPython @('-m', 'pip', 'install', '--disable-pip-version-check', '-r', 'requirements-translation.txt')
        Invoke-Checked $venvPython @('-B', 'install_translation_model.py')
    }

    $compilerArgs = @('/nologo', '/target:winexe', '/optimize+', '/codepage:65001',
                     '/out:PaperRecorder.exe', '/win32icon:PaperRecorder.ico',
                     '/resource:Desktop.xaml,Desktop.xaml',
                     "/r:$framework\WPF\PresentationFramework.dll",
                     "/r:$framework\WPF\PresentationCore.dll",
                     "/r:$framework\WPF\WindowsBase.dll",
                     '/r:System.Xaml.dll', '/r:System.Web.Extensions.dll',
                     'Desktop.cs', 'MetadataEditor.cs')
    Invoke-Checked $compiler $compilerArgs
    Write-Host 'Build complete. Open PaperRecorder.exe to start.'
} finally {
    Pop-Location
}
