# persistent OCR helper (Windows built-in OCR + plain screen capture; no game access).
# stdin lines: "r x y w h scale [savepath]" -> [words {t,x,y}, centres normalized to the whole screen]
#              "g key x y w h" keep a frame | "o key scale [savepath]" -> {"s":frame kept,"w":words of the newest} | "k key path" save it | "d key" drop
#              "c x y x y .." -> r,g,b of several pixels | "s" -> "W H X Y" of the chosen screen | "l" -> list screens
#              "f path" -> words of an image file (tests) | "q" quits. A path is the rest of the line, spaces included
param([int]$Screen = -1)  # index in Screen.AllScreens, -1 = primary
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Drawing, System.Windows.Forms, System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
Add-Type -Namespace W -Name D -MemberDefinition '[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool SetProcessDPIAware();'
$null = [W.D]::SetProcessDPIAware()  # real pixels on scaled displays
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
$eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$all = [System.Windows.Forms.Screen]::AllScreens
$scr = if ($Screen -ge 0 -and $Screen -lt $all.Count) { $all[$Screen].Bounds } else { [System.Windows.Forms.Screen]::PrimaryScreen.Bounds }
$PAD = 20
(Get-Process -Id $PID).PriorityClass = "BelowNormal"  # never compete with the game for CPU  # border in scaled pixels: Windows OCR misses text touching the edge

function Grab($x, $y, $w, $h) {
  $bmp = New-Object System.Drawing.Bitmap $w, $h
  $g = [System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen($x + $scr.X, $y + $scr.Y, 0, 0, $bmp.Size); $g.Dispose(); $bmp
}
function Words($bmp, $ox, $oy, $scale, $NW, $NH) {  # $bmp: original-size crop; scaled + padded in memory, no PNG round trip
  $W2 = [int]($bmp.Width * $scale) + 2 * $PAD; $H2 = [int]($bmp.Height * $scale) + 2 * $PAD
  $big = New-Object System.Drawing.Bitmap $W2, $H2
  $g = [System.Drawing.Graphics]::FromImage($big); $g.Clear([System.Drawing.Color]::Black)
  $g.InterpolationMode = 'HighQualityBicubic'; $g.DrawImage($bmp, $PAD, $PAD, [int]($bmp.Width * $scale), [int]($bmp.Height * $scale)); $g.Dispose()
  $ms = New-Object System.IO.MemoryStream; $big.Save($ms, [System.Drawing.Imaging.ImageFormat]::Bmp); $big.Dispose()
  $ras = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($ms)
  $dec = Wait ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($ras)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $sb = Wait ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $res = Wait ($eng.RecognizeAsync($sb)) ([Windows.Media.Ocr.OcrResult]); $ms.Dispose()
  $out = @(); foreach ($l in $res.Lines) { foreach ($x in $l.Words) { $r = $x.BoundingRect
    $cx = $ox + ($r.X + $r.Width / 2 - $PAD) / $scale; $cy = $oy + ($r.Y + $r.Height / 2 - $PAD) / $scale
    $out += [pscustomobject]@{ t = $x.Text; x = [math]::Round($cx / $NW, 4); y = [math]::Round($cy / $NH, 4) } } }
  , $out
}
$store = @{}  # name -> up to 4 grabbed frames {bmp,x,y}: "capture first, read afterwards" (a skipped page can still be read)
function Drop($key) { if ($store.ContainsKey($key)) { foreach ($f in $store[$key]) { $f.bmp.Dispose() }; $store.Remove($key) } }
while (($line = [Console]::In.ReadLine()) -ne $null) {
  $a = $line.Split(' ')
  $rest = { param($n) $line.Split([char[]]' ', $n + 1)[$n] }  # argument n to the end of the line: a path may hold spaces
  try {
    if ($a[0] -eq 'q') { break }
    elseif ($a[0] -eq 's') { [Console]::Out.WriteLine("$($scr.Width) $($scr.Height) $($scr.X) $($scr.Y)") }
    elseif ($a[0] -eq 'l') { [Console]::Out.WriteLine((($all | ForEach-Object { $i = [array]::IndexOf($all, $_); "$i $($_.Bounds.Width)x$($_.Bounds.Height) at $($_.Bounds.X),$($_.Bounds.Y)$(if ($_.Primary) { ' primary' })" }) -join '; ')) }
    elseif ($a[0] -eq 'c') {  # "c x y x y ..." -> "r,g,b r,g,b ..." (several pixels, one screen grab of their bounding box, one round trip)
      $xs = @(); $ys = @(); for ($i = 1; $i + 1 -lt $a.Count; $i += 2) { $xs += [int]$a[$i]; $ys += [int]$a[$i + 1] }
      $x0 = [int]($xs | Measure-Object -Minimum).Minimum; $y0 = [int]($ys | Measure-Object -Minimum).Minimum
      $b = Grab $x0 $y0 ([int]((($xs | Measure-Object -Maximum).Maximum) - $x0 + 1)) ([int]((($ys | Measure-Object -Maximum).Maximum) - $y0 + 1))
      $o = for ($i = 0; $i -lt $xs.Count; $i++) { $c = $b.GetPixel($xs[$i] - $x0, $ys[$i] - $y0); "$($c.R),$($c.G),$($c.B)" }; $b.Dispose()
      [Console]::Out.WriteLine($o -join ' ')
    } elseif ($a[0] -eq 'g') {  # "g key x y w h": grab and keep (about 10 ms; the slow OCR comes later)
      $x, $y, $w, $h = [int]$a[2], [int]$a[3], [int]$a[4], [int]$a[5]
      if (-not $store.ContainsKey($a[1])) { $store[$a[1]] = New-Object System.Collections.ArrayList }
      $l = $store[$a[1]]; [void]$l.Add(@{ bmp = (Grab $x $y $w $h); x = $x; y = $y })
      while ($l.Count -gt 4) { $l[0].bmp.Dispose(); $l.RemoveAt(0) }
      [Console]::Out.WriteLine($l.Count)
    } elseif ($a[0] -eq 'o') {  # "o key scale [savepath]": words of the newest kept frame
      $words = @(); $ok = $false
      if ($store.ContainsKey($a[1]) -and $store[$a[1]].Count -gt 0) { $f = $store[$a[1]][$store[$a[1]].Count - 1]; $ok = $true
        if ($a.Count -gt 3) { $f.bmp.Save((& $rest 3)) }
        $words = Words $f.bmp $f.x $f.y ([double]$a[2]) $scr.Width $scr.Height }
      [Console]::Out.WriteLine((ConvertTo-Json -Compress -InputObject ([pscustomobject]@{ s = $ok; w = @($words) })))
    } elseif ($a[0] -eq 'k') {
      if ($store.ContainsKey($a[1]) -and $store[$a[1]].Count -gt 0) { $store[$a[1]][$store[$a[1]].Count - 1].bmp.Save((& $rest 2)) }; [Console]::Out.WriteLine('0')
    } elseif ($a[0] -eq 'd') { Drop $a[1]; [Console]::Out.WriteLine('0')
    } elseif ($a[0] -eq 'f') {
      $bmp = [System.Drawing.Bitmap]::FromFile((Resolve-Path $line.Substring(2)).Path)
      $s = Words $bmp 0 0 2 $bmp.Width $bmp.Height; $bmp.Dispose()  # file words are normalized to the image
      [Console]::Out.WriteLine((ConvertTo-Json -Compress -InputObject @($s)))
    } else {  # "r x y w h scale [savepath]"
      $x, $y, $w, $h = [int]$a[1], [int]$a[2], [int]$a[3], [int]$a[4]
      $bmp = Grab $x $y $w $h
      if ($a.Count -gt 6) { $bmp.Save((& $rest 6)) }
      $words = Words $bmp $x $y ([double]$a[5]) $scr.Width $scr.Height; $bmp.Dispose()
      [Console]::Out.WriteLine((ConvertTo-Json -Compress -InputObject @($words)))
    }
  } catch { [Console]::Out.WriteLine($(if ($a[0] -eq 'r') { '[]' } else { '{"s":false,"w":[]}' })) }
}
