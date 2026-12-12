# Generate synthetic fixtures using the installed Windows Russian voice.
param([ValidateSet("voice","terms")][string]$Suite="voice")
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$OutputFolder = Join-Path $PSScriptRoot "reports/$Suite"
New-Item -Path $OutputFolder -ItemType Directory -Force | Out-Null
$Speaker = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $Voice = $Speaker.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'ru-RU' } | Select-Object -First 1
    if (-not $Voice) { throw 'Install a Russian voice for Windows.' }
    $Speaker.SelectVoice($Voice.VoiceInfo.Name)
    $Format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
    $Phrases = Get-Content -Encoding utf8 -LiteralPath (Join-Path $PSScriptRoot "$Suite-phrases.txt")
    for ($i = 0; $i -lt $Phrases.Length; $i++) {
        $Speaker.SetOutputToWaveFile((Join-Path $OutputFolder "$i.wav"), $Format)
        $Speaker.Speak($Phrases[$i])
        $Speaker.SetOutputToNull()
    }
    Write-Output $Voice.VoiceInfo.Name
} finally {
    $Speaker.Dispose()
}
