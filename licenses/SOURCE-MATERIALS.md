# Source materials

The release will provide versioned source and build materials alongside its
binary downloads. This draft records what has been collected and which records
still need verification. Release download links are pending.

- **FFmpeg 8.1.1 export tools.** The preserved materials include the source
  archive, build recipe, compiler and package versions, configuration, and tool
  checksums. Corresponding source for the statically linked dependencies and
  runtime components still needs review.
- **Qt 6.11.2 and PySide6/Shiboken 6.11.2.** Official module and binding archives
  have been preserved. The exact Qt wheel configuration and patch provenance,
  plus notices for bundled dependencies such as PDFium and Mesa if retained,
  still need verification.
- **Qt preview FFmpeg 7.1.5.** The FFmpeg source archive matches the checksum in
  Qt's Windows provisioning script. The recipe and the installed DLL configure
  string are preserved in the development records.

See [third-party notices](THIRD-PARTY-NOTICES.md) and the
[library replacement instructions](LIBRARY-REPLACEMENT.md).
