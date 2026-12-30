SYSTEMS = {
    "Synology": {
        "skip": ["@eadir", "@tmp", "@sharebin", "#recycle", "#snapshot", ".synologyworkingdirectory"],
        "thumbnails": ["@eadir"],
        "path": r"^/volume\d+/",
        "keep_empty": ["Drive", "Photos"],
    },
    "QNAP": {
        "skip": ["@recycle", "@recently-snapshot", ".streams"],
        "thumbnails": [".@__thumb"],
        "path": r"^/share/(CACHEDEV\d+_DATA/)?",
    },
    "Asustor, UGREEN": {"path": r"^/volume\d+/"},
    "Unraid": {"skip": [".recycle.bin", "appdata"], "path": r"^/mnt/(user0?|disk\d+|cache)/"},
    "TrueNAS": {"skip": [".zfs", ".ix-apps", "ix-applications", ".recycle"], "path": r"^/mnt/[^/]+/"},
    "OpenMediaVault": {"skip": ["lost+found"], "path": r"^/srv/dev-disk-by-[^/]+/"},
    "Nextcloud, ownCloud": {"skip": ["files_trashbin", "files_versions", "files_encryption"]},
    "Btrfs, snapper": {"skip": [".snapshots", ".snapshot"]},
    "Windows": {"skip": ["$recycle.bin", "system volume information", "appdata"]},
    "macOS": {
        "skip": [
            ".trashes",
            ".trash",
            ".fseventsd",
            ".spotlight-v100",
            ".temporaryitems",
            ".documentrevisions-v100",
            ".appledouble",
            ".appledb",
            ".appledesktop",
        ],
        "bundles": [".photoslibrary", ".sparsebundle", ".app", ".fcpbundle", ".imovielibrary", ".logicx"],
    },
    "Linux": {"skip": [".trash-1000", "lost+found"]},
    "Syncthing, Resilio": {"skip": [".stfolder", ".stversions", ".sync"]},
    "Google Drive, Dropbox (their programs)": {
        "skip": [".tmp.drivedownload", ".tmp.driveupload", ".shortcut-targets-by-id", ".dropbox.cache"]
    },
    "Version control": {"skip": [".git", ".svn", ".hg"]},
}

USER_HOMES = "homes"


def _all(key):
    return [x for s in SYSTEMS.values() for x in s.get(key, ())]


THUMBNAILS = frozenset(_all("thumbnails"))
SKIP = frozenset(_all("skip")) | THUMBNAILS
BUNDLES = tuple(_all("bundles"))
KEEP_EMPTY = frozenset(_all("keep_empty"))
PATHS = [s["path"] for s in SYSTEMS.values() if "path" in s]
