# Replacing bundled libraries

Steve Encoder does not impose a signature or integrity check on replacement
libraries. Replacement components must preserve the APIs/ABIs the program uses.
These instructions grant no additional license to any third-party component.

## Portable application folder

1. Close Steve Encoder. Copy the complete extracted application folder to a
   writable location, retaining an untouched backup.
2. Replace Qt DLLs/plugins under `_internal/PySide6` with a mutually compatible
   Windows x64 release-build set. Keep the Qt 6.11/PySide6 6.11.2 ABI, compatible
   MSVC runtime, and plugin subdirectories such as `plugins/platforms` and
   `plugins/multimedia`. Rebuilding the same source release is the starting point.
3. If changing PySide6 or Shiboken, replace their corresponding `.pyd` and `.dll`
   files under `_internal/PySide6` and `_internal/shiboken6`. Changes to embedded
   Python wrapper modules require rebuilding the application against the modified
   packages using the repository source and release specification.
4. Qt's preview FFmpeg DLLs are under `_internal/PySide6`: avcodec-61,
   avformat-61, avutil-59, swresample-5 and swscale-8. Replace a compatible set
   together with its dependencies. The separate export executables are under
   `_internal/tools`; keep their command-line capabilities compatible with the
   application.
5. Launch `Steve Encoder.exe` from that copy. Check media selection, playback,
   seeking, custom audio, fades, volume and a short USM export. Restore your
   backup if the replacement is incompatible.

## Standalone executable

PyInstaller's single-file executable extracts bundled libraries to a temporary
directory on launch; editing that temporary copy is not a persistent replacement
method. Use the portable download for direct replacement, or rebuild the
standalone executable from the application source with the modified dependencies.

## Rebuilding the application

Set up the source checkout as described in its README. Install your modified
Qt/PySide6/Shiboken packages into the Python environment used for packaging,
keeping their APIs compatible with the application. Replace `tools/ffmpeg.exe`
and `tools/ffprobe.exe` if rebuilding the export tools. From the repository root:

```text
& .\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm --workpath .\build_release --distpath .\dist_release "Steve Encoder Release.spec"
```

This produces `dist_release/Steve Encoder/Steve Encoder.exe` and its `_internal`
folder. Distribute the whole application folder. Its dependency notices are
under `_internal/licenses`, and the application MIT license is `_internal/LICENSE`.

For standalone output, make a copy of the release specification. Pass
`a.binaries` and `a.datas` to EXE after `a.scripts`, remove `exclude_binaries=True`,
and remove the COLLECT call. Preserve the source/asset paths and the unwanted
PDF/virtual-keyboard/ICU filters. Run PyInstaller against that copy. If the copied
specification is outside the repository, make its input paths absolute.

The dependency source package contains official source archives and preserved
build instructions. Rebuilding the vendor Qt libraries or running the application
against independently modified Qt libraries has not been tested by this project.
No compatibility with arbitrary library versions or byte-identical rebuild is
promised.
