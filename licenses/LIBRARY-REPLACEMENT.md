# Replacing libraries in the folder-based release

These instructions apply to **Steve Encoder Release.spec**, not the legacy
single-file executable. No integrity check in Steve Encoder prevents replacing
its libraries. Replacement must preserve the APIs/ABIs used by the application.

1. Close Steve Encoder. Copy the entire installed application folder to a
   writable location and retain an untouched backup.
2. In that copy, replace the relevant libraries under `_internal/PySide6`.
   Qt DLLs and plugins must form a compatible set: Windows x64, release build,
   compatible MSVC runtime, and compatible Qt 6.11/PySide6 6.11.2 ABI. Keep plugin
   subdirectories such as `plugins/platforms` and `plugins/multimedia` intact.
   Prefer rebuilding the same source version with your changes.
3. If changing PySide6 or Shiboken, also replace the corresponding `.pyd` and
   `.dll` files in `_internal/PySide6` and `_internal/shiboken6`. Changes to Python
   wrapper modules embedded by PyInstaller require rebuilding the application
   against the modified packages, using the project source and release spec.
4. Qt's preview FFmpeg libraries are in `_internal/PySide6`: avcodec-61,
   avformat-61, avutil-59, swresample-5 and swscale-8 DLLs. Supply an ABI-compatible
   set and its dependencies. These are separate from the export executables in
   `_internal/tools`; keep the latter's command-line capabilities compatible
   with the application if replacing them.
5. Launch `Steve Encoder.exe` from the copied folder. Check video selection,
   preview/playback/seeking, custom audio, fades, volume and a short USM encode.
   Restore the backup if your replacement is incompatible.

Rebuild from the project root (an appropriate Python environment is required):

```powershell
.\.venv\Scripts\python.exe -B -m PyInstaller --noconfirm --workpath .\build_release --distpath .\dist_release 'Steve Encoder Release.spec'
```

Distribute the **whole** `dist_release/Steve Encoder` directory. The executable
alone is insufficient. The installer should copy this directory without
preventing replacement of these libraries. License documents reside in
`_internal/licenses`.

Validation boundary: directory contents can be inspected automatically; running
with independently modified Qt libraries has not yet been tested. No claim of
binary compatibility with arbitrary Qt/FFmpeg versions is made.
