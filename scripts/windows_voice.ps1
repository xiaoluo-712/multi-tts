# Use Windows PowerShell 5.1. Receive UTF-8 JSON via stdin, return JSON or raw WAV.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$utf8 = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $utf8
$reader = [System.IO.StreamReader]::new([Console]::OpenStandardInput(), $utf8)
$request = ConvertFrom-Json -InputObject $reader.ReadToEnd()
$reader.Dispose()

Add-Type -AssemblyName System.Speech
$desktop = [System.Speech.Synthesis.SpeechSynthesizer]::new()
$voices = @()
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $oneCore = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType=WindowsRuntime]::AllVoices
    foreach ($v in $oneCore) {
        $voices += [pscustomobject]@{name=$v.DisplayName; language=$v.Language; gender=$v.Gender.ToString(); engine='WinRT'}
    }
} catch {
    # Older installations may only provide the desktop speech API.
    $oneCore = @()
}
foreach ($v in $desktop.GetInstalledVoices()) {
    if ($v.Enabled) {
        $voices += [pscustomobject]@{name=$v.VoiceInfo.Name; language=$v.VoiceInfo.Culture.Name; gender=$v.VoiceInfo.Gender.ToString(); engine='SAPI'}
    }
}
if ($request.list) {
    ConvertTo-Json -InputObject $voices -Compress
    $desktop.Dispose()
    exit 0
}

if ($request.voice) {
    $voice = $voices | Where-Object { $_.name -eq $request.voice } | Select-Object -First 1
} else {
    $voice = $voices | Where-Object { $_.language -eq 'zh-CN' } | Select-Object -First 1
    if (-not $voice) { $voice = $voices | Select-Object -First 1 }
}
if (-not $voice) { exit 3 }

$outputStream = [Console]::OpenStandardOutput()
if ($voice.engine -eq 'WinRT') {
    $desktop.Dispose()
    $synth = [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::new()
    try {
        $synth.Voice = $oneCore | Where-Object { $_.DisplayName -eq $voice.name } | Select-Object -First 1
        if ($request.speed -ne 1.0) { $synth.Options.SpeakingRate = [double]$request.speed }
        $operation = $synth.SynthesizeTextToStreamAsync([string]$request.text)
        $method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
            $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Length -eq 1 -and
            $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
        } | Select-Object -First 1
        $task = $method.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null, @($operation))
        $result = $task.GetAwaiter().GetResult()
        $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($result)
        $stream.CopyTo($outputStream)
        $stream.Dispose()
    } finally {
        $synth.Dispose()
    }
} else {
    $stream = [System.IO.MemoryStream]::new()
    try {
        $desktop.SelectVoice($voice.name)
        $desktop.Rate = [Math]::Round(5 * [Math]::Log([double]$request.speed, 2))
        $desktop.SetOutputToWaveStream($stream)
        $desktop.Speak([string]$request.text)
        $desktop.SetOutputToNull()
        $stream.WriteTo($outputStream)
    } finally {
        $desktop.Dispose()
        $stream.Dispose()
    }
}
$outputStream.Flush()
