# FinalsTracker research: how similar tools work, and what to refine

## 1. How comparable tools are built
- **OverTrack** (Apex and Overwatch, open source): a pipeline of per-frame "processors". Each one is gated by a cheap "shortcircuit" check, so the expensive OCR only runs on the right screen. https://github.com/overtrack-gg/overtrack-cv
- **ScoreSight** (general scoreboard OCR): uses fixed boxes, and each box has a field type (number, time or text), a regex and a preprocessing chain: binarize (global or adaptive), dilate, deskew, rescale, invert, auto-crop. It also has output averaging, rules that reject impossible values, and per-box states (new, unchanged, rejected, empty). Its README says PaddleOCR reads about 95% of real scoreboard values against about 31% for default Tesseract. That is the project's own figure with no method given. https://github.com/occ-ai/scoresight
- **Apex and Valorant OCR scripts**: Tesseract on fixed regions of an end-of-game screenshot, written to CSV, with the game in windowed mode. https://github.com/Rosswell/apex-ocr , https://www.github.com/tam0w/valorant-data-extraction
- **A screen-reading tracker for THE FINALS already exists.** thefinals.gg's "The Finals Stats" runs on Overwolf and "reads what is already on your screen" with AI, picking up matches automatically. This is their own claim. https://thefinals.gg/tracker

Patterns these tools share, which your tool partly has already:
1. Fixed regions of interest (ROIs) at normalized positions.
2. A cheap screen-ID gate before OCR (pixel or template checks, not OCR).
3. Typed fields with regex and range validation.
4. Values accepted only when consecutive reads agree.

## 2. Windows OCR and capture facts
- **Small text and lone digits get dropped.** Windows.Media.Ocr returned nothing below about 50 px tall, and 2x nearest-neighbour upscaling fixed it (https://learn.microsoft.com/en-us/answers/questions/692284/). A lone "1" is often missed while digits with text nearby are read (https://learn.microsoft.com/en-us/answers/questions/84018/). Upscaling by 200-300% is the fix people report most consistently. These match your dropped zeros and dropped big italic numbers.
- **Windows OCR has few settings.** There is no character whitelist and no page-segmentation mode, so the fixes have to be preprocessing and post-parsing. `MaxImageDimension` exists, but the docs do not give its value (**unverified**). https://learn.microsoft.com/uwp/api/windows.media.ocr.ocrengine.maximagedimension
- **The newer Windows App SDK TextRecognizer** is "faster and more accurate", but it runs only on NPU (Copilot+) PCs and needs a packaged app. It does not suit this tool. https://learn.microsoft.com/windows/ai/apis/text-recognition
- **Capture speed.** GDI BitBlt / CopyFromScreen is the slowest method: it reads back from the GPU's framebuffer (https://devblogs.microsoft.com/oldnewthing/20211223-00/?p=106050). DXGI Desktop Duplication and Windows.Graphics.Capture reach 240+ fps (https://github.com/ra1nty/DXcam). That speed only matters for video-rate capture. You grab a few small regions every 2 s, so CopyFromScreen costs a few milliseconds and is not the bottleneck. In borderless mode the composited desktop is captured correctly. Not measured on your PC.
- **Your helper already avoids the big costs.** `ocr.ps1` is a persistent process, so PowerShell starts only once. The remaining waste is writing a PNG to disk and decoding it again before every OCR call.

## 3. Anti-cheat and terms of service
- Embark's guidance (help-centre pages at id.embark.games; the anti-cheat FAQ returned 404 when fetched today) allows some third-party overlays. It bans tools that alter gameplay or give an advantage, and warns that external software "that interacts with the game" may trigger violations. I found no statement that names screen capture or OCR (**unverified either way**).
- Your tool only reads composited desktop pixels after the match ends, the same way OBS or the Snipping Tool does. It never opens the game process, so it is about as low-risk as a tool can be. thefinals.gg ships the same approach publicly. Ask Embark support if you want a written answer.
- **Overwolf GEP for THE FINALS** (live page): `match_start`, `match_end`, `elimination` (count), `death`, plus `game_info.scene` (lobby, ingame, death, summary) and `steam_id`. There is no result, map, mode or damage. If you ever used Overwolf, `scene=summary` would be a reliable "match ended" trigger. Your OCR data is richer. https://dev.overwolf.com/ow-native/live-game-data-gep/supported-games/the-finals

## 4. Refinements, best value first
All of these are stdlib or built into .NET and PowerShell unless flagged.

| # | Refinement | Expected gain | Effort |
|---|---|---|---|
| 1 | **Upscale before OCR.** Scale each crop 2-3x in `ocr.ps1` (`Graphics.DrawImage` with `InterpolationMode` HighQualityBicubic or NearestNeighbor), and pad it with a 10-20 px plain border. | Biggest accuracy gain: fixes most dropped zeros and lone digits. | Small, ~5 lines |
| 2 | **Settle detection.** Before reading a tab, sample about 20 pixels in the ROI 250 ms apart and read only when two samples match. Replace the fixed retry count with "keep polling while the screen ID still matches". | Removes blank reads during fade-ins, and fixes the team page giving up while you are still on the podium. | Small |
| 3 | **Grayscale, threshold and invert** with `ColorMatrix` / `ImageAttributes`, so text becomes black on white. To isolate white or gold text, keep pixels above a brightness threshold, or by hue for gold. Try both the raw and the processed image and keep the read that passes validation. | Medium to large on stylized italic numbers. | Small to medium |
| 4 | **Skip the PNG.** Save the bitmap to a `MemoryStream` (BMP format) and hand it to `BitmapDecoder`, or copy its bytes into a `SoftwareBitmap`. | About 10-30 ms saved per read (estimate, not measured). | Small |
| 5 | **Digit post-fix and validation.** Map O to 0, I/l to 1, S to 5, B to 8 in number fields; give each field a range; check numbers across tabs (kills on Personal Performance = kills on Scoreboard; your combat score in the team cards = the Scoreboard figure). On a mismatch, re-read that ROI. | Catches most remaining misreads. | Small |
| 6 | **Fuzzy name match.** Use `difflib.SequenceMatcher` on uppercase text with `_` and spaces removed, threshold about 0.6 ("UMP POST" scores about 0.75 against "LAMPPOST"). Also try to locate your row by its highlight colour (needs checking on a screenshot). | Reliable scoreboard row. | Tiny |
| 7 | **Voting.** Read each tab 2-3 times about 300 ms apart and keep the value that most reads agree on, per field. | Medium; costs about 1 s per tab. | Small |
| 8 | **Pixel gate instead of polling the OCR strip.** Check a few fixed pixels or a small grayscale template of the tab header (mean absolute difference) every 1-2 s, and OCR only when it matches. | Cuts idle CPU about 10x; OCR runs only on after-match screens. | Medium (needs reference crops) |
| 9 | **Per-ROI OCR.** OCR only the small boxes around each number, not the whole panel. | Faster, and fewer words merging together. | Medium |
| 10 | **Dependency, only if 1-7 still fail on big italic digits:** Tesseract with `--psm 7 -c tessedit_char_whitelist=0123456789`, or PaddleOCR (heavier, best on stylized fonts per ScoreSight). | Probably large for digits. | Medium, plus an install |

Skip DXGI or WGC capture: there is nothing to gain at your polling rate.

Not verified: Windows OCR's best scale factor (test 2x against 3x on your screenshots), the anti-cheat FAQ text (404), and all timing estimates.
