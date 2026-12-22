# Third-party notices

Steve Encoder's application code is licensed under the MIT License. Dependencies,
the font and artwork retain their own licenses and copyrights.

| Component | Version | Included license/notice files |
| --- | --- | --- |
| Python | 3.12.10 | python/LICENSE.txt, including Python's bundled component notices |
| Qt, PySide6 and Shiboken | 6.11.2 | qt/ and pyside-shiboken/; LGPLv3 alternative |
| Components within Qt | Versions recorded in the upstream notices | qt/THIRD-PARTY-NOTICES.txt |
| FFmpeg/ffprobe export tools | 8.1.1 | ffmpeg-export/; LGPLv2.1 or later |
| Qt preview FFmpeg | 7.1.5 | ffmpeg-preview/; LGPLv2.1 or later |
| dav1d and export zlib | 1.5.4 and 1.4 | ffmpeg-export/dav1d/ and ffmpeg-export/zlib/ |
| Preview zlib | 1.3.1 | ffmpeg-preview/zlib-1.3.1-LICENSE |
| GCC and MinGW-w64 runtime components | GCC 16.2.0; MinGW-w64 14.0.0.r598.ge3d18511f | ffmpeg-export/libgcc/, libwinpthread/, crt/ and headers/; GCC Runtime Library Exception included |
| Mesa and its LLVM component | 11.2.2 and 3.6.2 | mesa/ and llvm/ |
| OpenSSL libcrypto | 3.0.16 | openssl/; Apache-2.0 |
| Microsoft Visual C++ runtime | Vendor-supplied Python/Qt versions | microsoft-runtime/; Microsoft terms |
| Sevastopol Interface | 1.0 | Copyright RNRCFan 2015; embedded FontStruct Non-Commercial License; redistribution permission remains unverified |

Qt is copyright The Qt Company Ltd. and its contributors. FFmpeg is copyright
the FFmpeg developers. Other copyright and attribution notices are retained in
the files above. Xenomorph artwork is by Sal (pienipallosalaatti); the application
MIT license does not grant rights to the font or artwork.

The LGPL components may be modified and redistributed under their own terms.
Steve Encoder's own terms do not prohibit reverse engineering for debugging
modifications to those components. The GPL text is included because LGPLv3
incorporates it; its presence does not license the entire application under GPL.

The release specification excludes Qt Virtual Keyboard, Qt PDF/PDFium and the
unused Qt Quick/QML libraries. Upstream license collections may include texts
for optional source components that are not present in the application.

[Dependency source materials](SOURCE-MATERIALS.md) and
[library replacement instructions](LIBRARY-REPLACEMENT.md) accompany this file.
The Microsoft runtime terms and redistribution references are retained under
microsoft-runtime/; this notice itself does not establish redistribution rights.

PyInstaller 6.22.2 supplies the bootloader under its packaging exception:
https://pyinstaller.org/en/stable/license.html
