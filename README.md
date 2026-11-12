# Steve Encoder

Steve Encoder is a Windows app for converting video to USM and replacing the
Alien: Isolation menu video. The editor supports trimming, custom audio,
volume adjustments, and fades. You can also save a USM without modifying the game.

## Build from source

Use Windows x64 and Python 3.12.10. From this directory in PowerShell:

```powershell
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Create a `tools` folder beside `main.py` and put the project's tested Windows
x64 FFmpeg 8.1.1 binaries there. The development copies can be used to review
this draft locally. The plan is to distribute those same binaries as a
versioned release download.

| File | Expected SHA-256 |
| --- | --- |
| `tools/ffmpeg.exe` | `5e807d08dfd28a29861f7e6bcfa4f904bf2f889eabeed69acceb568fa2a345e0` |
| `tools/ffprobe.exe` | `6807283244b742f437f34e6e9f83a5f3c8f14857ff453c7004b4ddceec7a7ad7` |

```powershell
Get-FileHash -Algorithm SHA256 .\tools\ffmpeg.exe, .\tools\ffprobe.exe
& .\.venv\Scripts\python.exe -m PyInstaller --clean --workpath .\build_release --distpath .\dist_release 'Steve Encoder Release.spec'
& '.\dist_release\Steve Encoder\Steve Encoder.exe'
```

Keep the entire `dist_release/Steve Encoder` folder together. To run from source
with the same tools, use `& .\.venv\Scripts\python.exe .\main.py`.

See [third-party notices](licenses/THIRD-PARTY-NOTICES.md),
[source materials](licenses/SOURCE-MATERIALS.md), and the
[library replacement instructions](licenses/LIBRARY-REPLACEMENT.md).
