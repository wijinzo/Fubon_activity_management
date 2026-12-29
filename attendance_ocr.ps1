# Windows OCR. A fixed-size grayscale strip arrives on stdin. No image files or names are written.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$lang = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | Where-Object LanguageTag -Like 'zh-Hant*' | Select-Object -First 1
if (!$lang) { throw 'Traditional Chinese OCR unavailable' }
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
$bytes = [Convert]::FromBase64String([Console]::In.ReadToEnd())
$height = [int]($bytes.Length / 400)
$buffer = [System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer($bytes)
$bitmap = [Windows.Graphics.Imaging.SoftwareBitmap]::CreateCopyFromBuffer($buffer,[Windows.Graphics.Imaging.BitmapPixelFormat]::Gray8,400,$height)
$method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
$task = $method.MakeGenericMethod([Windows.Media.Ocr.OcrResult]).Invoke($null,@($engine.RecognizeAsync($bitmap)))
$results = @('') * [int]($height / 80)
foreach ($line in $task.GetAwaiter().GetResult().Lines) {
  foreach ($word in $line.Words) {
    $box = $word.BoundingRect
    $idx = [int][Math]::Floor(($box.Y + $box.Height / 2) / 80)
    if ($idx -lt $results.Length) { $results[$idx] += $word.Text }
  }
}
ConvertTo-Json -InputObject $results -Compress
