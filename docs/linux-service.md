# Linux service

NAS Tidy as a systemd service with a user of its own.

## Install

```bash
sudo useradd --system --create-home --home-dir /var/lib/nas-tidy nas-tidy
sudo mkdir -p /opt/nas-tidy
sudo curl -fL -o /opt/nas-tidy/nas-tidy-linux https://github.com/Trawis/nas-tidy/releases/latest/download/nas-tidy-linux
sudo chmod 755 /opt/nas-tidy /opt/nas-tidy/nas-tidy-linux
```

`/etc/systemd/system/nas-tidy.service`, with your own folders:

```ini
[Unit]
Description=NAS Tidy
Wants=network-online.target
After=network-online.target

[Service]
User=nas-tidy
Environment=CONFIG_DIR=/var/lib/nas-tidy
ExecStart=/opt/nas-tidy/nas-tidy-linux /srv/files --lan --no-browser
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now nas-tidy
```

The user `nas-tidy` needs write access to your folders. Open `http://<ip>:8765` and set a login.

## Updates from the page (optional)

The service can't replace its own program, because that belongs to root. This adds a small updater that can:

```bash
sudo /opt/nas-tidy/nas-tidy-linux --install-updater nas-tidy.service
```

Then: **Settings → Updates → Update now**. It needs a login.

**A service you already have:** version 1.0.0 has no updater, so replace the program once by hand (below), make it and its folder belong to root, then run the command above. Your service file, arguments, drop-ins, database and login stay as they are.

| Added | What |
|---|---|
| `/etc/nas-tidy-updater.json` | service, program and user, only root can change it |
| `nas-tidy-updater.path` | waits for a request |
| `nas-tidy-updater.service` | runs once per request, as root |
| `/var/lib/nas-tidy-updater` | state, previous version, inbox for requests |

- NAS Tidy can only ask for `update` or `rollback`. No address, path or version is taken from it
- The updater finds the release itself, checks size, SHA-256, format and version, and refuses older versions
- It replaces the program only if nobody but root can change it and its folder
- It stops the service, replaces the program, starts it and checks that the new version answers. If not, the previous version comes back

**Remove:** the service itself stays.

```bash
sudo /opt/nas-tidy/nas-tidy-linux --remove-updater
```

## Update by hand

```bash
sudo curl -fL -o /opt/nas-tidy/new https://github.com/Trawis/nas-tidy/releases/latest/download/nas-tidy-linux
sudo chmod 755 /opt/nas-tidy/new
sudo systemctl stop nas-tidy
sudo mv /opt/nas-tidy/new /opt/nas-tidy/nas-tidy-linux
sudo systemctl start nas-tidy
```

## What is kept

One previous version, until the next update, for **Go back**. Next to it, in `update` in the config folder: a copy of the database and of `login.json`, `folders.json` and `rclone.conf` from right before the update.

- Going back keeps everything you changed since the update
- The copies come back by themselves only if an update fails and the old version can't read the database any more. The newer database stays as `newer-<date>.db`
- **Go back** isn't offered if the newer version has changed the format of the database
- Your files are never part of it

Log: `journalctl -u nas-tidy-updater`. Behind a proxy: `sudo systemctl edit nas-tidy-updater.service` and add `[Service]` with `Environment=HTTPS_PROXY=http://…`
