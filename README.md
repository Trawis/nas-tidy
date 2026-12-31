# NAS Tidy

Finds duplicates and large files, sorts, renames, and names movies and shows. For a NAS, a computer and clouds.

[![Find duplicates, check the plan, apply, undo](docs/demo.gif)](https://trawis.github.io/nas-tidy/)

**[Open the demo](https://trawis.github.io/nas-tidy/)** (made-up files, nothing to install) · [Manual](https://trawis.github.io/nas-tidy/#manual) · [Algorithms](https://trawis.github.io/nas-tidy/#algorithms)

- Nothing is deleted: removed files go to `_to_delete`
- Every change is a plan: preview, apply, undo
- The last copy always stays

## NAS (Docker)

1. Create a folder with an empty folder `config` in it
2. Put `docker-compose.yml` from the [latest release](../../releases/latest) there and set `user` (`id yourname` over SSH), `TZ` and `volumes`
3. Give `config` to that user and start:

   ```bash
   sudo chown -R 1026:100 config
   ```

   ```bash
   sudo docker compose up -d
   ```
4. Open `http://<nas-ip>:8765`

Synology: instead of the last command, Container Manager → Project → Create.

| System | Shared folders | Usual user |
|---|---|---|
| Synology | `/volume1/<name>` | `1026:100` |
| Asustor, UGREEN | `/volume1/<name>` | |
| QNAP | `/share/<name>` | |
| TrueNAS | `/mnt/<pool>/<dataset>` | `568:568` |
| Unraid | `/mnt/user/<name>` | `99:100` |
| OpenMediaVault | `/srv/dev-disk-by-uuid-…/<name>` | `1000:100` |

**Update:** `sudo docker compose pull`, then `sudo docker compose up -d`

## Computer

Download the program, or the source code for `start.sh`, from the [latest release](../../releases/latest).

- **Windows:** `nas-tidy.exe` (not signed: **More info → Run anyway**)
- **Linux:** `chmod +x nas-tidy-linux`, then `./nas-tidy-linux ~/Documents`
- **macOS (Apple silicon):** `chmod +x nas-tidy-macos`, `xattr -d com.apple.quarantine nas-tidy-macos` (not signed), then `./nas-tidy-macos ~/Documents`
- **Any system with Python 3.11+:** `sh start.sh ~/Documents`

`--add` adds a folder, `--lan` opens it to your network. As a service: [Linux service](docs/linux-service.md)

**Update:** Settings → Updates → Update now. It needs a login and can also run by itself. With `start.sh`: download the new source code

Its `config` folder: `%LOCALAPPDATA%\NAS Tidy`, `~/Library/Application Support/NAS Tidy` or `~/.local/share/nas-tidy`.

## Clouds

Google Drive, OneDrive, Dropbox, S3, Nextcloud and [more](https://rclone.org/overview/), through [rclone](https://rclone.org/downloads/).

1. `rclone config` with a short name such as `gdrive`
2. Computer: `sh start.sh ~/Documents gdrive:`
3. NAS: `rclone.conf` into `config`, and `CLOUDS: 'gdrive:'` in `docker-compose.yml`

Files are not moved into or out of a cloud.

## Optional

- **Login:** password, authenticator app, Google, GitHub or OpenID Connect. Locked out: delete `config/login.json`, restart. Behind a proxy: pass `Host` and `X-Forwarded-Proto`. Other settings: `APP_PASSWORD`, `ALLOWED_HOSTS`
- **Similar videos:** need FFmpeg, one click in the app, or as a [separate download](https://github.com/Trawis/nas-tidy/releases/tag/ffmpeg-9.1) for Linux, Windows, macOS and NAS
- **Movies & TV:** names for Plex, Jellyfin, Emby and Kodi, with [IMDb](https://www.imdb.com), [TMDB](https://www.themoviedb.org), [TheTVDB](https://thetvdb.com), [TVmaze](https://www.tvmaze.com) or [OMDb](https://www.omdbapi.com). Only titles, years, seasons and IDs are sent
- **AI:** suggests folders and names, with [Ollama](https://ollama.com), [LM Studio](https://lmstudio.ai), Claude Code, Codex, OpenCode or llm. Gets file names and, if allowed, the start of documents. For a NAS: `nas-tidy.exe --ai claude` on your computer

## Before you start

- Have a backup and try a small folder first
- Leave out folders of photo apps, Radarr, Sonarr and torrents: they lose track of moved files
- Don't open the port to the internet, use a VPN
- Without a login, everyone in your network can move files
- The app asks GitHub for the newest version, once a day unless you change that in **Settings → Updates**. It installs nothing unless you say so
- Restore: copy a file from `config/backup` to `config/restore.db`, restart, scan

## License

[GPL-3.0](LICENSE), no warranty
