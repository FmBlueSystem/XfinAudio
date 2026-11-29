# Notice

XfinAudio is developed by Freddy Molina at BlueSystem.io (Audio Division).

XfinAudio source is distributed under GPL-3.0-only. See `LICENSE` for the license text.

## Project posture

XfinAudio is a personal, non-commercial, community-gifted open-source project. It is published as source code and as Python source/wheel packages. It is not sold, licensed for profit, or offered as a commercial service. Community redistribution of the source code or wheel must comply with GPL-3.0-only and the licenses of third-party dependencies.

## Distribution intent

The intended distribution is source publication and Python package installation (for example via `pip`, `pipx`, or `uv tool`). In that form the dependency resolver fetches mutagen and other dependencies directly from PyPI. Qt/PySide6 is no longer a dependency of XfinAudio. under their own licenses. This model is believed to present low legal risk for a non-commercial community project, but it is not a legal clearance.

Binary, signed, notarized, or bundled app distribution is a separate activity with additional licensing obligations (Qt/PySide6 is no longer bundled) and remains pending formal legal review before any public redistribution.

## Third-party dependency posture

The project keeps a third-party dependency inventory in `docs/third-party-license-inventory.md`. That inventory is evidence only: it records package metadata available to the project and highlights items that need review.

Known review caveats:

- Qt/PySide6 is no longer a dependency and is not bundled; binary/app bundle redistribution obligations for the remaining third-party dependencies (for example FFmpeg) require legal review before any public redistribution.
- mutagen licensing and redistribution obligations require legal review before binary/app bundle redistribution.
- librosa, numpy, scipy, and other scientific-Python transitive dependencies must be reviewed before binary/app bundle redistribution.
- essentia 2.1b6.dev1389 (Music Technology Group, Universitat Pompeu Fabra) is a runtime dependency used only for the advisory second-opinion key estimate («Tonalidad dudosa»). An environment marker in `pyproject.toml` has it installed only on CPython 3.12 and 3.13 on macOS (x86_64, arm64) and Linux x86_64, the platforms its wheel-only release covers; elsewhere XfinAudio installs without it and only the key stage is skipped (`keyAvailable: false`). A marker cannot express the C library or the macOS version, so on musl Linux x86_64 (for example Alpine), on Apple silicon below macOS 15 and on Intel Macs below macOS 13 the marker still selects essentia, no compatible wheel exists (the published wheels are `manylinux_2_17_x86_64`, `macosx_15_0_arm64` and `macosx_13_0_x86_64`) and there is no sdist: installation fails there; the key stage is not skipped. It is licensed AGPL-3.0-only. GPLv3 §13 permits combining GPL-3.0-only XfinAudio with an AGPLv3 library in one work; each part keeps its own licence, and a redistributed binary must carry essentia's licence text and corresponding source. Its wheels vendor further native libraries (an older FFmpeg, x264, FFTW and others) that need their own review before binary/app bundle redistribution. See `docs/third-party-license-inventory.md`.
- Other third-party dependencies must be reviewed before binary/app bundle redistribution.

## Trademarks

XfinAudio is an independent project and is not affiliated with, endorsed by, or sponsored by any third-party companies whose products or trademarks are referenced.

- **Mixed In Key** is a trademark of Mixed In Key LLC.
- **Serato**, **Serato DJ Pro**, and related marks are trademarks or registered trademarks of Serato Limited (or Serato Audio Research Ltd.).
- **Camelot**, **Camelot Wheel**, and **Camelot System** are trademarks of Mixed In Key LLC.
- **Open Key Notation** is an open standard and not a proprietary trademark.

All other trademarks, service marks, trade names, logos, and brand identifiers referenced in this project are the property of their respective owners. References to these marks are made solely for descriptive and interoperability purposes under nominative fair use.

## Legal limitation

No legal advice or legal clearance is implied by this notice, the dependency inventory, or any release-readiness documentation. Source publication under GPL-3.0-only does not by itself clear packaged binaries, signed/notarized apps, DMGs, installers, or bundled dependencies for redistribution.
