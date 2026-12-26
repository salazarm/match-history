Add-Type -AssemblyName System.Drawing,System.Runtime.WindowsRuntime
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class LeagueWindow {
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out System.Drawing.Rectangle r);
 [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref System.Drawing.Point p);
 [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@ -ReferencedAssemblies System.Drawing
[void][LeagueWindow]::SetProcessDPIAware()
$engine = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]::TryCreateFromUserProfileLanguages()
if (!$engine) { throw 'Install a Windows OCR language pack' }
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1 } | Select-Object -First 1
function Read-Operation($operation, $type) {
  $task = $asTask.MakeGenericMethod($type).Invoke($null,@($operation))
  $task.GetAwaiter().GetResult()
}
$decoderType = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$bitmapType = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$resultType = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
function Read-CardText($image) {
  $memory = New-Object System.IO.MemoryStream
  try {
    $image.Save($memory,[Drawing.Imaging.ImageFormat]::Bmp)
    $memory.Position=0
    $stream=[System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($memory)
    $decoder=Read-Operation ($decoderType::CreateAsync($stream)) $decoderType
    $bitmap=Read-Operation ($decoder.GetSoftwareBitmapAsync()) $bitmapType
    $result=Read-Operation ($engine.RecognizeAsync($bitmap)) $resultType
    foreach ($line in $result.Lines) {
      $rect=($line.Words | Select-Object -First 1).BoundingRect
      $last=($line.Words | Select-Object -Last 1).BoundingRect
      $center=([double]@($rect.X)[0]+[double]@($last.X)[0]+[double]@($last.Width)[0])/2
      [pscustomobject]@{text=$line.Text;x=$center/$image.Width;y=[double]@($rect.Y)[0]/$image.Height}
    }
  } finally {
    if ($bitmap) {$bitmap.Dispose()}
    $memory.Dispose()
  }
}
function Read-LeagueCards {
  $game=Get-Process -Name 'League of Legends' -ErrorAction SilentlyContinue | Where-Object {$_.MainWindowHandle -eq [LeagueWindow]::GetForegroundWindow()} | Select-Object -First 1
  if (!$game) { return }
  $rect=New-Object Drawing.Rectangle
  $point=New-Object Drawing.Point
  if (![LeagueWindow]::GetClientRect($game.MainWindowHandle,[ref]$rect) -or ![LeagueWindow]::ClientToScreen($game.MainWindowHandle,[ref]$point)) {return}
  $width=[int]($rect.Width * 0.78)
  $height=[int]($rect.Height * 0.34)
  if ($width -lt 400) {return}
  $image=New-Object Drawing.Bitmap($width,$height)
  $graphics=[Drawing.Graphics]::FromImage($image)
  try {
    $graphics.CopyFromScreen($point.X+[int]($rect.Width*0.11),$point.Y+[int]($rect.Height*0.28),0,0,$image.Size)
    if ($game.MainWindowHandle -eq [LeagueWindow]::GetForegroundWindow()) {Read-CardText $image}
  } finally {$graphics.Dispose();$image.Dispose()}
}
