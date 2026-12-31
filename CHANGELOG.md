# Changelog

All notable changes to NAS Tidy are listed here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.4.0] - 2026-12-31

### Added

- **Settings → Schedule:** scan and find duplicates daily or weekly. Never changes a file. Can prepare a plan for new files in chosen folders.
- **Duplicates → Similar videos:** the same video in another size, format or quality. Needs FFmpeg, which you install yourself.
- A ready-made program for macOS on Apple silicon.
- **Duplicates → Keep:** choose which copy stays in all sets: suggested, oldest, newest or from a folder.

### Security

- Wrong passwords: the wait grows from 1 to 15 minutes, so short passwords can't be guessed in a day.
- Programs and the Docker image have a proof that they were built from this repository.
- Everything that goes into the programs and the image is pinned with checksums.
- Only the owner can read the log file.

## [1.3.1] - 2026-12-30

### Fixed

- Phone: the page no longer scrolls under the open menu.

## [1.3.0] - 2026-12-30

### Added

- Plans: delete applied and undone plans from the list.

## [1.2.0] - 2026-12-30

### Added

- Organize: choose what happens to existing subfolders: leave, move whole, sort but keep the path, or split up.
- Johnny.Decimal: give a whole folder a place or its own number.
- Plans: warn when folders get split, and count the files that get a number because the name is taken.

### Changed

- Organize leaves existing subfolders as they are, unless you choose otherwise.

## [1.1.1] - 2026-12-30

### Fixed

- A music file with an endless artist name could block the app.
- Overview: folders in Docker, not only clouds. The number of duplicates says if the search had a minimum size or only some folders.
- Plans: the total counts only selected changes.
- Setup continues at the scan after a reload.

## [1.1.0] - 2026-12-30

### Added

- **Settings → Updates:** check now, release notes, install a new version, go back to the previous one. For the Linux and Windows programs, with a login.
- Automatic installation of updates, off unless turned on.
- How often to check for updates: daily, weekly, monthly or never.
- Updates for a Linux service whose program belongs to root: `--install-updater`, see [Linux service](docs/linux-service.md).

### Changed

- Docker and source installations show how to update them.

## [1.0.0] - 2026-12-30

First release.

### Added

- **Duplicates:** identical files and similar photos, in all or chosen folders. The last copy always stays.
- **Space:** large and old files, junk, empty folders.
- **Organize:** sorts files by type and date.
- **Rename:** cleans up names, adds dates, corrects wrong file extensions.
- **Movies & TV:** names for Plex, Jellyfin, Emby and Kodi, with IMDb, TMDB, TheTVDB, TVmaze or OMDb.
- **Johnny.Decimal:** numbered folders, sorts documents by keywords.
- **AI (optional):** suggests folders and names, with Ollama, LM Studio, Claude Code, Codex and others.
- **Plans:** every change is listed first and can be undone. Nothing is deleted.
- **Clouds** through rclone, login with password, authenticator app, Google, GitHub or OpenID Connect, preview of files.
- For NAS systems with Docker (Intel/AMD and ARM), Windows, Linux and macOS.
- A link next to the version when a newer one is available. Off: **Settings → Updates**.

[Unreleased]: https://github.com/Trawis/nas-tidy/compare/v1.4.0...HEAD
[1.4.0]: https://github.com/Trawis/nas-tidy/compare/v1.3.1...v1.4.0
[1.3.1]: https://github.com/Trawis/nas-tidy/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/Trawis/nas-tidy/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/Trawis/nas-tidy/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/Trawis/nas-tidy/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/Trawis/nas-tidy/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Trawis/nas-tidy/releases/tag/v1.0.0
