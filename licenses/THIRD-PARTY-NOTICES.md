# Steve Encoder: third-party notices

This directory preserves third-party license texts. These licenses apply to the
respective components, not automatically to Steve Encoder's application code.
This collection is in preparation; see SOURCE-MATERIALS.md for outstanding work.

| Component | Version | License materials |
| --- | --- | --- |
| Python | 3.12.10 | python/LICENSE.txt, copied from the Python installation used to build the application; includes bundled third-party notices |
| Qt, PySide6, Shiboken | 6.11.2 | qt/LGPL-3.0-only.txt and qt/GPL-3.0-only.txt (the GPL text is incorporated by LGPLv3) |
| FFmpeg and ffprobe export tools | 8.1.1 | ffmpeg-export/COPYING.LGPLv2.1 and LICENSE.md |
| Qt preview FFmpeg libraries | 7.1.5 | ffmpeg-preview/COPYING.LGPLv2.1 and LICENSE.md |
| Export-tool dependencies and runtimes | See preserved build records | ffmpeg-export/dav1d, zlib, libgcc, libwinpthread, crt and headers |
| Sevastopol Interface | 1.0 | Copyright RNRCFan 2015; embedded license identifies FontStruct Non-Commercial License. Redistribution permission remains unverified. |

Qt is copyright its respective contributors and The Qt Company Ltd. FFmpeg is
copyright the FFmpeg developers. Individual copyright statements and conditions
are retained in the supplied license files and corresponding source materials.
No blanket permission for third-party assets is granted by the application's license.

The included LGPL components may be modified and redistributed under their
applicable licenses. Nothing in this notice restricts reverse engineering for
debugging modifications to those components. They carry the warranty disclaimers
in their license texts.

Qt license texts were obtained from the official qt/qtbase v6.11.2 repository:
https://github.com/qt/qtbase/tree/v6.11.2/LICENSES

General upstream information:
- https://www.qt.io/development/open-source-lgpl-obligations
- https://ffmpeg.org/legal.html
- https://docs.python.org/3.12/license.html

Qt's internal third-party notices (including image libraries/PDFium), exact MSVC
runtime terms, and source/build correspondence still require completion. This
document must not be represented as a completed distribution clearance.
