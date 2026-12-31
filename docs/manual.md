# Manual

Installation: [README](../README.md), as a Linux service: [linux-service.md](linux-service.md). To try it first: [demo](https://trawis.github.io/nas-tidy/). How it decides: [algorithms](algorithms.md).

```mermaid
flowchart TD
  A(["Scan"])
  A --> B
  B["Plan: a list of changes"]
  B --> C
  C{{"All right?"}}
  C -->|no| C1["deselect or discard"]
  C -->|yes| D
  D["Apply"]
  D --> E
  E{{"Something wrong?"}}
  E -->|yes| E1["Undo"]
  E -->|no| F
  F(["Empty _to_delete yourself"])
```

Never overwrites a file, never moves the last copy.

## First cleanup

1. Have a backup and start with a small folder
2. **Overview → Scan**
3. **Duplicates → Find duplicates**. Takes hours for several TB, stop and continue any time
4. Check the copies marked **keep**, or pick another one. Deselect sets that should stay
5. **Create plan**, check the list, **Apply**
6. Something wrong: **Plans → Undo**
7. All good: empty `_to_delete` yourself. Only that frees the space

## Pages

| Page | What | Note |
|---|---|---|
| Overview | Scan, totals | Scan again after changes elsewhere |
| Duplicates | Identical files, similar photos, similar videos | **Keep:** suggested, oldest, newest or from a folder. Similar photos and videos: nothing is selected for you |
| Space | Large and old files, junk, empty folders | Click a box in the map to open it |
| Organize | Sorts by type and date | Existing subfolders stay, unless you choose otherwise |
| Rename | Cleans up names, adds dates | Camera names and numbered series stay |
| Movies & TV | Names for Plex, Jellyfin, Emby, Kodi | Leave out Radarr and Sonarr folders |
| Johnny.Decimal | Numbered folders, for whole folders and single documents | Saved as you type |
| AI | Suggests folders and names | You select what you want |
| Plans | Apply, undo, delete, CSV | Undo newer plans first. A deleted plan can't be undone |
| Settings | Excluded folders, login, preview, schedule, updates, backup, log | |

Preview (the eye next to a file) is off until you turn it on in **Settings**. Not for clouds.

## Similar videos

**Duplicates → Similar videos** finds the same video in another size, format or quality. The one with the largest picture is marked as best. Compare them before you remove one: an enlarged copy also has a large picture. Not found: a version with another length, or cropped.

- Can take hours the first time. Stop and continue any time, what was looked at stays saved
- Files in clouds and videos under one second are left out

Needs [FFmpeg](https://ffmpeg.org/download.html). NAS Tidy doesn't contain or download it.

| Where | How |
|---|---|
| Computer | Install it so that `ffmpeg` works in a terminal, then restart NAS Tidy. Installed elsewhere: put the path of the program into the environment variable `FFMPEG` |
| NAS (Docker) | Get a static Linux build for the processor of your NAS. In `docker-compose.yml` add `FFMPEG: '/ffmpeg'` under `environment` and `- /volume1/docker/ffmpeg:/ffmpeg:ro` under `volumes`, with your own path on the left |

The path can't be set on the page. Otherwise anyone who can open it could make NAS Tidy start another program.

## Existing subfolders

**Organize** sorts the loose files of the chosen folder. For its subfolders you choose:

| Choice | `Trip/Beach/photo.jpg` becomes |
|---|---|
| Leave as is | not moved |
| Move whole | `Photos & Videos/Trip/Beach/photo.jpg`, with everything else in `Trip` |
| Sort, keep path | `Photos & Videos/Trip/Beach/photo.jpg`, other types go to their own folder |
| Split up | `Photos & Videos/2023/2023-05/photo.jpg` |

- Move whole: a folder goes where at least two thirds of its files belong. Mixed folders stay
- Software projects, and folders with a hidden or excluded folder inside, are never taken apart: they stay
- A plan that splits folders says how many

**Johnny.Decimal:** choose the folder to sort, then a place for each folder in it. *New number* turns `Flat` into `13.03 Flat`. Folders whose name has a keyword are filled in.

## Names and dates

| New name | `scan_invoice (1).pdf` becomes |
|---|---|
| Keep the name | `scan invoice.pdf` |
| Date, then the name | `2023-05-12 scan invoice.pdf` |
| Folder name, then the name | `Bank scan invoice.pdf` |

The date comes from the file name, then the photo or video, then a Google Photos export, then the last change.

**Johnny.Decimal:** a document goes to the folder whose keyword is in its name. Case, accents and script don't matter.

```text
10-19 Life admin
  12 Money
    12.03 Invoices & receipts | invoice, receipt, bill
```

## Movies & TV

1. Choose movies, TV shows or anime, and the folders. **Find titles**
2. Optional: **Look up titles**. Only sure matches get selected
3. **Create plan**, check it, **Apply**

| Before | After |
|---|---|
| `The.Matrix.1999.DVDRip/matrix.avi` | `The Matrix (1999)/The Matrix (1999).avi` |
| `Friends/Friends.1x02.avi` | `Friends/Season 01/Friends - S01E02.avi` |
| the same, looked up, with **ID in folder names** | `Friends (1994) {tvdb-79168}/Season 01/Friends (1994) - S01E02.avi` |

| Source | Needs | Gets from you |
|---|---|---|
| IMDb | 830 MB download | Nothing |
| TMDB, OMDb | Free key | Titles, years, seasons, IDs |
| TheTVDB | Key | The same |
| TVmaze (TV shows) | Nothing | The same |

- **Anime:** for numbers that count through all seasons, such as `Attack on Titan - 26.mkv`
- **Wrong episode numbers:** click **Episodes** and correct them
- **ID in folder names:** `{tvdb-81189}` for Plex, Emby, Jellyfin 12, or `[tvdbid-81189]` for Jellyfin and Emby
- Try one title first: some media servers forget what you have watched

## AI

- **Same computer:** choose it under **AI → Connection**
- **NAS:** run `nas-tidy.exe --ai claude` on your computer, enter the URL and key it shows, keep the window open
- File names go to the company behind it, document text only with **Send start of documents**

## Login

**Settings → Login**. Without one, everyone in your network can open the app on a NAS. On a computer, only that computer can.

| Login | Needs |
|---|---|
| Password | 4 characters |
| Two-factor authentication | Authenticator app |
| Google, GitHub, own login server | A client there with the redirect URL from NAS Tidy. Google: https and a domain name |

## Schedule

**Settings → Schedule**. Scans and then finds duplicates, daily or weekly at a set time. Off until you turn it on.

- Only looks: a scheduled run never moves, renames or removes a file
- **Plan for new files in:** after the scan, a plan sorts the loose files of these folders as set at **Organize**. It waits in **Plans** until you apply it. Files changed in the last 10 minutes are left out, they may still be copied
- Searches with the folders and minimum size of your last search
- Waits while another job is running. A run missed because the app was off starts once, soon after the next start
- **Overview** shows the last run and what it found
- NAS: the time follows `TZ` in `docker-compose.yml`

## Updates

**Settings → Updates**. Looks for a new version daily, weekly, monthly or never.

| Where | Update |
|---|---|
| Windows, Linux, macOS | **Update now**, or **Install automatically**. Needs a login |
| Linux service | The same, after [one command](linux-service.md#updates-from-the-page-optional) |
| NAS (Docker) | `docker compose pull`, then `docker compose up -d` |
| `start.sh` | Download the new source code |

If a new version doesn't start, the old one comes back by itself. **Go back** returns to the previous version and keeps your changes.

## The _to_delete folder

| File | Goes to |
|---|---|
| `photo/2019/a.jpg` | `photo/_to_delete/<date>/2019/a.jpg` |
| `homes/anna/Drive/b.pdf` | `homes/anna/_to_delete/<date>/Drive/b.pdf` |

Undo works until you empty it. Another name: **Settings → Folder for removed files**. On Synology, emptied files may still be in `#recycle`.

## Backup

Settings and undo history are saved to `backup` in the config folder after every plan, the newest 10 stay. Your own files are not in it.

Restore: copy a backup into the config folder as `restore.db`, restart, scan.

## Problems

| You see | Do |
|---|---|
| Can't write to the config folder | Write access to `config` for the user in `docker-compose.yml` |
| No shared folders | Check `volumes` |
| Read-only or not readable | **Settings → Folder access → Check**, then give the user write access. Synology: Control Panel → Shared Folder → Edit → Permissions. Windows: Folder → Properties → Security. macOS: System Settings → Privacy & Security → Files and Folders |
| Can't log in | Delete `login.json` in the config folder, restart |
| Skipped files | Reason in the plan, then **Try the rest again** |
| Partly undone | Undo the newer plan first, or connect the disk |
| AI not connected | Start Ollama or LM Studio, check the firewall |
| Already running | Another copy uses the same config folder |
| Not connected | Connect the disk or cloud, scan |

## Careful with

- **Photo apps:** moved photos can lose albums and faces. Leave their folders out
- **Internet:** don't open the port, use a VPN
- **Shared links** to moved files stop working
- **OneDrive, iCloud:** online-only files are downloaded when compared
