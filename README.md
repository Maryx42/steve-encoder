# Steve Encoder

<p>
  <img src="assets/Steve_Encoder_README_img.png" alt="Steve Encoder"><br>
  <sub>Xenomorph artwork by Sal (pienipallosalaatti)</sub>
</p>

Create custom Alien: Isolation menu backgrounds from videos, animated GIFs and still images.

Steve Encoder converts your media into USM using FFmpeg and a custom Python muxer. You can replace the game's menu background directly or export a USM file to a location of your choice.

## Features

- Video input: MP4, MOV, MKV, AVI, WebM and M4V.
- Animated GIF input.
- Still-image input: PNG, JPG/JPEG, BMP and static WebP.
- Steam and Epic Games installation detection.
- A 60-second default timeline for still images.
- Trimming, custom audio, silence, volume adjustment, and video/audio fades.
- Frame stepping and audio waveform previews.
- Aspect-ratio preservation within a 1920×1080 output frame.
- Menu backup and restoration.

## Download

Download the Windows x64 build from [Releases](https://github.com/Maryx42/steve-encoder/releases).

Choose either:

- **Steve Encoder.exe** — a standalone executable.
- **Steve-Encoder-Portable.zip** — extract the entire ZIP, then run `Steve Encoder.exe` inside the extracted folder.

No installation is required. Both downloads include the required FFmpeg tools and Python runtime.

## Usage

1. Click the input area or drag a supported file onto it.
2. Optionally select **Edit Video** to trim the timeline, choose audio, adjust volume or add fades. Click **Apply** to keep your changes.
3. Choose a video bitrate. The default is 30 Mbps. The maximum is adjusted according to the input duration.
4. Choose an output mode:
   - **Replace Alien: Isolation menu (Steam)** writes the result to your Steam installation.
   - **Replace Alien: Isolation menu (Epic Games)** writes the result to your Epic Games installation.
   - **Save custom USM** lets you choose a custom output location.
5. Click **Encode to USM** and wait for completion.

Steam is selected by default. Selecting Epic Games searches for that installation. If the selected installation is not detected, use **Locate Alien: Isolation** to select its installation folder. This button is disabled once the location is known.

### Restoring the menu

Before the first replacement, Steve Encoder copies the existing menu video to `KGCROP_backup.usm` beside the game's `KGCROP.usm` file. Steam and Epic Games installations each have their own backup.

Select the output mode for the installation you want to restore, then click **Restore Original Menu**. The button is disabled when no backup exists for that installation.

The backup preserves whichever menu video was present before Steve Encoder's first replacement. If it was already modified, restoring the backup restores that modified version.

### Still images

Still images have a 60-second default timeline. You can shorten it in the editor and add audio and fades.

### Output resolution

The exported USM uses a 1920×1080 frame. The entire picture is fitted inside it while preserving its proportions, with unused space filled in black.

## Run from source

The tested environment is Windows x64 with Python 3.12.10.

From the repository folder in PowerShell:

```text
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Download [the developer tools](https://github.com/Maryx42/steve-encoder/releases/download/v1.0/Steve_Encoder_Developer_Tools.zip) and extract the ZIP into the repository folder.

The result should include:

```text
steve-encoder/
├── main.py
├── mux_usm.py
├── video_editor.py
├── still_image_preview.py
└── tools/
    ├── ffmpeg.exe
    └── ffprobe.exe
```

Run the application:

```text
& .\.venv\Scripts\python.exe .\main.py
```

The tools ZIP contains the project's tested FFmpeg 8.1.1 build. The expected SHA-256 values are:

| File | SHA-256 |
| --- | --- |
| `ffmpeg.exe` | `5e807d08dfd28a29861f7e6bcfa4f904bf2f889eabeed69acceb568fa2a345e0` |
| `ffprobe.exe` | `6807283244b742f437f34e6e9f83a5f3c8f14857ff453c7004b4ddceec7a7ad7` |

To check your copies:

```text
Get-FileHash -Algorithm SHA256 .\tools\ffmpeg.exe, .\tools\ffprobe.exe
```

After completing the source setup:

```text
& .\.venv\Scripts\python.exe -m PyInstaller --clean --workpath .\build_release --distpath .\dist_release "Steve Encoder Release.spec"
```

Launch the result:

```text
& ".\dist_release\Steve Encoder\Steve Encoder.exe"
```

This build produces an application folder. Keep its executable and `_internal` folder together when distributing it.

## Technical documentation

- [How the custom USM muxer works](docs/MUX_USM.md)
- [Third-party notices](licenses/THIRD-PARTY-NOTICES.md)
- [Dependency source materials](licenses/SOURCE-MATERIALS.md)
- [Replacing bundled libraries](licenses/LIBRARY-REPLACEMENT.md)

## Feedback

For a bug report, include the input format, the steps you followed, any error message, and whether you used the packaged application or ran from source.

## License

Steve Encoder's application code is licensed under the [MIT License](LICENSE).

Third-party libraries, the font and artwork retain their respective licenses
and permissions. See [Third-party notices](licenses/THIRD-PARTY-NOTICES.md).