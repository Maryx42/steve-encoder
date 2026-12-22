# Dependency source materials

Download [Steve_Encoder_Dependency_Sources.zip](https://github.com/Maryx42/steve-encoder/releases/download/v1.0/Steve_Encoder_Dependency_Sources.zip)
from the application release. This separate download is for source access and
rebuilding; it is not required to run the application.

It contains:
- FFmpeg 8.1.1 source, this project's export build recipe/configuration, toolchain
  version records and tested binary fingerprints.
- dav1d 1.5.4 and zlib 1.4 source as inputs for rebuilding the export tools.
- Qt 6.11.2 sources for qtbase, qtmultimedia, qtsvg and qtimageformats, plus
  PySide6/Shiboken 6.11.2 and the versioned Qt build/provisioning scripts.
- Qt's FFmpeg n7.1.5 source archive matching its provisioning fingerprint,
  observed preview DLL build configuration, and zlib 1.3.1 source.
- Component license notices, a file-integrity manifest and build/replacement
  instructions.

Qt Quick/QML and PDF sources are not included because the release specification
excludes those unused libraries. Mesa/LLVM and OpenSSL source archives and
binary toolchain packages have been omitted; their applicable notices remain.

The export records describe this project's tested build. Qt/PySide6 sources
are official releases matching the vendor-reported versions; the vendor wheel's
complete original build command and patch provenance have not been independently
verified. This package does not claim a byte-identical rebuild. Raw logs that
dumped local environment information are excluded.

See [third-party notices](THIRD-PARTY-NOTICES.md) and
[replacement instructions](LIBRARY-REPLACEMENT.md).
