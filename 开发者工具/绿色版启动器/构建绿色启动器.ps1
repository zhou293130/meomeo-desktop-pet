$ErrorActionPreference = "Stop"

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$source = Join-Path $PSScriptRoot "MeoMeoLauncher.cs"
$icon = Join-Path $projectRoot "web_demo\assets\meomeo.ico"
$output = Join-Path $projectRoot "MeoMeoDesktopPet.exe"
$finalOutputName = "MeoMeo" + [char]0x684C + [char]0x5BA0 + ".exe"
$finalOutput = Join-Path $projectRoot $finalOutputName
$runnerOutputName = "MEO" + [char]0x684C + [char]0x5BA0 + [char]0x8FD0 + [char]0x884C + [char]0x5668 + ".exe"
$runnerOutput = Join-Path $projectRoot $runnerOutputName
$compilerCandidates = @(
    "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe",
    "C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"
)
$compiler = $compilerCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1

if (-not $compiler) {
    throw "Windows C# compiler was not found."
}
if (-not (Test-Path -LiteralPath $source)) {
    throw "Launcher source was not found: $source"
}
if (-not (Test-Path -LiteralPath $icon)) {
    throw "Application icon was not found: $icon"
}

& $compiler /nologo /target:winexe /platform:anycpu /optimize+ "/win32icon:$icon" /reference:System.Windows.Forms.dll /reference:System.Drawing.dll "/out:$output" $source
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $output)) {
    throw "Green launcher compilation failed."
}

Copy-Item -LiteralPath $output -Destination $finalOutput -Force
Remove-Item -LiteralPath $output -Force
Copy-Item -LiteralPath $finalOutput -Destination $runnerOutput -Force
Get-Item -LiteralPath $finalOutput, $runnerOutput | Select-Object FullName, Length, LastWriteTime
