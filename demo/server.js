const demoLike = {};
const demo = (() => {
  const Q = "_to_delete",
    GB = 2 ** 30,
    MB = 2 ** 20,
    KB = 1024,
    DAY = 86400,
    NOW = Date.now() / 1000;
  const TODAY = new Date().toLocaleDateString("sv");
  let seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647,
    int = (a, b) => a + Math.floor(rnd() * (b - a + 1)),
    pick = a => a[int(0, a.length - 1)];
  const EXT = {};
  for (const [k, v] of Object.entries(KIND_EXT)) v.split(" ").forEach(e => (EXT[e] = k));
  const split = p => {
    const i = p.lastIndexOf("/");
    return i < 0 ? ["", p] : [p.slice(0, i), p.slice(i + 1)];
  };
  const splitName = n => {
    const i = n.lastIndexOf(".");
    return i > 0 ? [n.slice(0, i), n.slice(i + 1)] : [n, ""];
  };
  const kindOf = n => {
    const e = splitName(n)[1].toLowerCase();
    return /^(\.ds_store|thumbs\.db|desktop\.ini)$|^(\._|~\$)|\.(tmp|crdownload|part)$/i.test(n) ? "junk" : EXT[e] || "other";
  };
  const CYR = {
    а: "a",
    б: "b",
    в: "v",
    г: "g",
    д: "d",
    ђ: "dj",
    е: "e",
    ж: "z",
    з: "z",
    и: "i",
    ј: "j",
    к: "k",
    л: "l",
    љ: "lj",
    м: "m",
    н: "n",
    њ: "nj",
    о: "o",
    п: "p",
    р: "r",
    с: "s",
    т: "t",
    ћ: "c",
    у: "u",
    ф: "f",
    х: "h",
    ц: "c",
    ч: "c",
    џ: "dz",
    ш: "s",
  };
  const plain = s =>
    s
      .toLowerCase()
      .replace(/[а-џ]/g, c => CYR[c] || c)
      .replace(/đ/g, "dj")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/_/g, " ");
  const same = s => s.normalize("NFC").toLowerCase();

  let disk = new Map(),
    dirs = new Set(),
    h = 0;
  const add = (path, size, daysAgo, hash) =>
    disk.set(path, { path, size: Math.round(size), mtime: NOW - daysAgo * DAY, h: hash || ++h });
  const copy = (from, to, daysAgo) => {
    const f = disk.get(from);
    add(to, f.size, daysAgo ?? 30, f.h);
  };
  const pad = n => String(n).padStart(2, "0");
  for (let y = 2015; y <= 2026; y++)
    for (let i = 0; i < 26; i++) {
      const m = int(1, y === 2026 ? 11 : 12),
        d = int(1, 28),
        age = (NOW - new Date(y, m - 1, d) / 1000) / DAY,
        stamp = `${y}${pad(m)}${pad(d)}_${pad(int(8, 21))}${pad(int(0, 59))}${pad(int(0, 59))}`;
      add(`photo/${y}/${y}-${pad(m)}/IMG_${stamp}.jpg`, int(2, 7) * MB + int(0, MB), age);
      if (i % 9 === 0) add(`video/Phone/VID_${stamp}.mp4`, int(80, 900) * MB, age);
    }
  for (const [t, y] of [
    ["Summer at the beach", 2019],
    ["Ski trip", 2020],
    ["Wedding Anna and Mark", 2021],
    ["Birthday Luke", 2022],
    ["Road trip Italy", 2023],
  ])
    add(`video/Family/${y} ${t}.mp4`, int(2, 11) * GB, (2026 - y) * 365 + 100);
  const docs =
    "Electricity bill 2023-01,Electricity bill 2023-02,Phone bill November 2022,Employment contract,Rental agreement,Tax return 2022,VAT form 2023,Resume Anna Miller,Medical report 2021-05-12,Car insurance policy,Bank statement 03.2023,Warranty washing machine,Manual television,Rechnung Strom 2022,Mietvertrag Wohnung,Facture Internet 2022,Apple pie recipe,Packing list,Lease agreement,Invoice 2041 hosting,Passport scan,Bank statement 2022-11,CV English,Manual oven,Meeting notes,Thesis,Lecture (1),Lecture (2),Lecture (3)".split(
      ",",
    );
  docs.forEach((n, i) =>
    add(`homes/anna/Drive/Documents/${n}.${i % 5 === 3 ? "docx" : "pdf"}`, int(60, 4200) * KB, int(40, 2600)),
  );
  "scan_gas_bill (1).pdf,scan_water_bill.pdf,IMG_4471.jpg,Roof_offer - Copy.docx,invoice_2024_118.pdf,Copy of Budget 2024.xlsx,setup_printer.exe,Scan 12.05.2023.pdf,gym_contract.pdf,tax_2023_certificate.pdf,Rechnung_Internet - Kopie.pdf,movie_subtitles.srt,beach_photos.zip,Notes from Mark.txt,passport_scan.pdf,warranty_laptop (1).pdf,Song Demo.mp3,presentation_final_v2.pptx"
    .split(",")
    .forEach(n => add(`homes/anna/Drive/Unsorted/${n}`, /zip|exe/.test(n) ? int(80, 700) * MB : int(40, 5000) * KB, int(3, 900)));
  for (const a of ["Queen/A Night at the Opera", "Daft Punk/Discovery", "Massive Attack/Mezzanine"])
    for (let i = 1; i <= 9; i++) add(`music/${a}/${pad(i)} Track ${i}.mp3`, int(5, 12) * MB, int(900, 3500));
  add("homes/mark/Downloads/ubuntu-24.04-desktop-amd64.iso", 5.7 * GB, 420);
  add("homes/mark/Downloads/Firefox Setup 128.exe", 61 * MB, 300);
  add("homes/mark/Drive/Backup old laptop 2016.zip", 38 * GB, 3300);
  add("homes/mark/Drive/Projects/web/package.json", 2 * KB, 200);
  add("homes/mark/Drive/Projects/web/index.js", 9 * KB, 200);
  "Travel plan Rome.docx,Book list.xlsx,Passport.pdf,Invoice_hosting_2024.pdf"
    .split(",")
    .forEach(n => add(`gdrive/Documents/${n}`, int(40, 3000) * KB, int(20, 900)));
  for (let i = 1; i <= 14; i++)
    add(`gdrive/Pictures/Rome 2024/PXL_202405${pad(i + 3)}_1${pad(int(0, 59))}${pad(int(0, 59))}.jpg`, int(2, 6) * MB, 950 - i);
  copy(
    [...disk.keys()].find(p => p.includes("/PXL_")),
    "gdrive/Pictures/Cover.jpg",
    400,
  );
  const FILMS = [
    ...[
      [
        ["www.site.com - The.Shawshank.Redemption.1994.BRRip.XviD.AC3-GRP.avi"],
        "The Shawshank Redemption",
        ["The Shawshank Redemption", "The Shawshank Redemption", 1994, "tt0111161"],
      ],
      [
        ["the godfather part ii (1974) [720p] {x264}.mp4"],
        "The godfather part ii",
        ["The Godfather Part II", "The Godfather Part II", 1974, "tt0071562"],
      ],
      [
        ["Pulp_Fiction_1994_DVDRip_CD1.avi", "Pulp_Fiction_1994_DVDRip_CD2.avi"],
        "Pulp Fiction",
        ["Pulp Fiction", "Pulp Fiction", 1994, "tt0110912"],
      ],
      [
        [
          "LOTR/Lord.of.the.Rings.The.Return.of.the.King.2003.EXTENDED.1080p.BluRay.x265-GRP.mkv",
          "LOTR/Lord.of.the.Rings.The.Return.of.the.King.2003.EXTENDED.1080p.BluRay.x265-GRP.en.srt",
        ],
        "Lord of the Rings The Return of the King",
        ["The Lord of the Rings: The Return of the King", "The Lord of the Rings: The Return of the King", 2003, "tt0167260"],
      ],
      [
        ["spirited.away.2001.jpn.eng.sub.720p.mkv"],
        "Spirited away",
        ["Spirited Away", "Sen to Chihiro no kamikakushi", 2001, "tt0245429"],
      ],
      [["Amelie.2001.FRENCH.DVDRip.XviD.avi"], "Amelie", ["Amélie", "Le Fabuleux Destin d'Amélie Poulain", 2001, "tt0211915"]],
      [["ALIEN (1979) DIRECTORS CUT.mkv"], "ALIEN", ["Alien", "Alien", 1979, "tt0078748"]],
      [
        ["Blade.Runner.2049.2017.2160p.WEB-DL.DDP5.1.mkv"],
        "Blade Runner 2049",
        ["Blade Runner 2049", "Blade Runner 2049", 2017, "tt1856101"],
      ],
    ].map(([files, title, m]) => [files, title, m[2], [m], "High", ""]),
    [
      ["The.Matrix.1999.1080p.BluRay.x264-GRP/matrix.mkv", "The.Matrix.1999.1080p.BluRay.x264-GRP/subtitles.en.srt"],
      "The Matrix",
      1999,
      [["The Matrix", "The Matrix", 1999, "tt0133093"]],
      "High",
      "",
    ],
    [
      ["Das.Boot.1981.German.DVDRip.avi", "Das.Boot.1981.German.DVDRip.srt"],
      "Das Boot",
      1981,
      [["Das Boot", "The Boat", 1981, "tt0082096"]],
      "High",
      "",
    ],
    [["Heat 1995 1080p.mkv"], "Heat", 1995, [["Heat", "Heat", 1995, "tt0113277"]], "High", ""],
    [
      ["Dune.mkv"],
      "Dune",
      null,
      [
        ["Dune: Part One", "Dune", 2021, "tt1160419"],
        ["Dune", "Dune", 1984, "tt0087182"],
      ],
      "Medium",
      "2 movies have this title",
    ],
    [["Inception (2010)/Inception (2010).mkv"], "Inception", 2010, [["Inception", "Inception", 2010, "tt1375666"]], "High", ""],
    [["Holiday Italy 2019.mp4"], "Holiday Italy", 2019, [], "Low", "Not found"],
    [["movie (1).mp4"], "Movie", null, [], "Low", "Not found"],
  ];
  const SHOWS = [
    ...[
      [
        ["The.Office.US.S02E01.720p.mkv", "the office us s02e02 HDTV.avi"],
        "The Office US",
        ["The Office (US)", "The Office", 2005, "tt0386676", "73244"],
      ],
      [
        ["Sherlock/sherlock_1x01_A_Study_in_Pink.avi", "Sherlock/Sherlock.S01E02.mkv", "Sherlock/Sherlock.S01E02.srt"],
        "Sherlock",
        ["Sherlock", "Sherlock", 2010, "tt1475582", "176941"],
      ],
      [
        [
          "Game of Thrones/S1/got.s01e01.mkv",
          "Game of Thrones/S1/got.s01e02.PROPER.mkv",
          "Game of Thrones/Season 02/Game.of.Thrones.S02E01-02.1080p.mkv",
        ],
        "Game of Thrones",
        ["Game of Thrones", "Game of Thrones", 2011, "tt0944947", "121361"],
      ],
      [
        ["Planet Earth/Planet.Earth.01.From.Pole.to.Pole.mkv", "Planet Earth/Planet.Earth.02.Mountains.mkv"],
        "Planet Earth",
        ["Planet Earth", "Planet Earth", 2006, "tt0795176", "79257"],
      ],
    ].map(([files, title, m]) => [files, title, null, [m], "High", ""]),
    [
      [
        "Breaking Bad/Season 1/Episode 01.avi",
        "Breaking Bad/Season 1/Episode 02.avi",
        "Breaking Bad/Season 1/Episode 02.en.srt",
        "Breaking Bad/Season 2/Episode 03.avi",
      ],
      "Breaking Bad",
      null,
      [["Breaking Bad", "Breaking Bad", 2008, "tt0903747", "81189"]],
      "High",
      "",
    ],
    [
      [
        "Dexter.S01.720p.BluRay-GRP/Dexter.S01E01.720p.mkv",
        "Dexter.S01.720p.BluRay-GRP/Dexter.S01E02.720p.mkv",
        "Dexter S02/2x05 - The Dark Defender.mkv",
        "unsorted/dexter.s03e01.hdtv.avi",
      ],
      "Dexter",
      null,
      [["Dexter", "Dexter", 2006, "tt0773262", "79349"]],
      "High",
      "",
    ],
    [
      ["Friends/Friends.S02E12E13.720p.mkv", "Friends/Friends.S02E12E13.720p.en.srt", "Friends/Friends 1x01.avi"],
      "Friends",
      null,
      [["Friends", "Friends", 1994, "tt0108778", "79168"]],
      "Medium",
      "7 shows have this title. This is the best known",
    ],
    [
      ["Naruto Shippuuden - 121.avi"],
      "Naruto Shippuuden",
      null,
      [["Naruto Shippuden", "Naruto: Shippuden", 2007, "tt0988824", "79824"]],
      "",
      "121 can mean episode 121, or season 1 episode 21",
    ],
    [["Dark (2017)/S02/Dark.S02E03.mkv"], "Dark", 2017, [["Dark", "Dark", 2017, "tt5753856", "334824"]], "High", ""],
  ];
  const ANIME = [
    [
      [
        "[Group] Attack on Titan - 24 [1080p].mkv",
        "[Group] Attack on Titan - 25 [1080p].mkv",
        "[Group] Attack on Titan - 26 [1080p].mkv",
        "[Group] Attack on Titan - 27 [1080p].mkv",
      ],
      "Attack on Titan",
      null,
      [["Attack on Titan", "Attack on Titan", 2013, "tt2560140", "267440"]],
      "High",
      "",
    ],
  ];
  const MEDIA = { movie: ["video/Movies", FILMS, 3], show: ["video/TV Shows", SHOWS, 1], anime: ["video/Anime", ANIME, 1] };
  for (const [d, list, size] of Object.values(MEDIA))
    list.forEach(t => t[0].forEach((f, i) => add(`${d}/${f}`, /srt$/.test(f) ? 70 * KB : size * GB + int(1, 900) * MB, 900 - i)));
  const like = [];
  [...disk.keys()]
    .filter(p => /^photo\/202[34]\//.test(p))
    .filter((p, i) => i % 7 === 2)
    .forEach((p, i) => {
      const f = disk.get(p),
        [d, n] = split(p),
        wa = `IMG-${n.slice(4, 12)}-WA${String(i * 3 + 4).padStart(4, "0")}.jpg`;
      const g = [p, `photo/WhatsApp Images/${wa}`];
      add(g[1], int(90, 400) * KB, (NOW - f.mtime) / DAY);
      demoLike[wa] = n;
      if (i % 3 === 0) {
        const b = n.replace(".jpg", " black and white.png");
        g.push(`${d}/${b}`);
        add(g[2], int(2, 5) * MB, 400);
        demoLike[b] = n;
      }
      like.push(g);
    });
  const TAGS = {};
  [
    ["Beyoncé", "Lemonade", "01 Formation"],
    ["Beyonce", "Lemonade", "track02"],
    ["AC/DC", "Back in Black", "ACDC-HellsBells"],
    ["", "", "Recording 14"],
  ].forEach(([a, b, n]) => {
    const p = `homes/mark/Downloads/Music/${n}.mp3`;
    add(p, int(4, 9) * MB, 500);
    if (a) TAGS[n + ".mp3"] = { artist: a.replace(/^Beyonce$/, "Beyoncé").replace("/", "-"), album: b };
  });
  const REAL = { "School logo.jpg": "png", "Receipt_camera.jpg": "heic" };
  Object.keys(REAL).forEach(n => add(`homes/anna/Drive/Unsorted/${n}`, int(300, 2500) * KB, 200));
  const ph = [...disk.keys()].filter(p => p.startsWith("photo/"));
  for (let i = 0; i < 46; i++) {
    const p = ph[i * 6];
    copy(p, `homes/mark/Downloads/Phone pictures/${split(p)[1]}`, 60);
  }
  for (let i = 0; i < 9; i++) {
    const p = ph[i * 17 + 3],
      [d, n] = split(p);
    copy(p, `${d}/${n.replace(".jpg", " (1).jpg")}`, 50);
  }
  copy("video/Family/2021 Wedding Anna and Mark.mp4", "homes/anna/Drive/Wedding/Wedding copy.mp4", 700);
  add("homes/mark/Downloads/wedding small.mp4", 212 * MB, 650);
  copy("video/Family/2019 Summer at the beach.mp4", "homes/mark/Desktop/Summer at the beach.mp4", 800);
  copy("homes/anna/Drive/Documents/Tax return 2022.pdf", "homes/anna/Drive/Unsorted/Tax return 2022 - Copy.pdf", 90);
  copy("homes/anna/Drive/Documents/Passport scan.pdf", "homes/mark/Downloads/Passport scan (1).pdf", 90);
  copy("homes/anna/Drive/Documents/Thesis.pdf", "homes/anna/Drive/Unsorted/Thesis (2).pdf", 100);
  copy("homes/anna/Drive/Documents/Thesis.pdf", "homes/mark/Downloads/Thesis.pdf", 100);
  for (let y = 2015; y <= 2024; y++) {
    add(`photo/${y}/Thumbs.db`, int(20, 900) * KB, 900);
    add(`photo/${y}/.DS_Store`, 6 * KB, 600);
  }
  const mess = (folder, names) =>
    names.split("|").forEach(n => {
      const [path, k] = n.split("=");
      add(`${folder}/${path}`, (+k || int(60, 2800)) * KB, int(20, 1400));
    });
  mess(
    "homes/anna/Drive/Unsorted",
    "scan0001.pdf|scan0002.pdf|scan0003.pdf|Scan_20230512_0001 (2).pdf|FINAL_final_v3 - Copy.docx|New Document (4).docx|untitled.docx|asdf.txt=3|invoice__2023__03.PDF|Re_ Fwd_ Rental contract signed.pdf|download (3).pdf|Résumé_ANNA_2024-NEW.docx|Copy of Address list.xlsx|dentist bill 3.2.2024.pdf|kitchen   quote - Copy (2).pdf|taxes 2022 REAL ONE.pdf|Müller_Rechnung_März 2023.pdf|water bill 05-2023 PAID.pdf|electricity.pdf.pdf|fw_ concert tickets.pdf|Screenshot 2024-03-11 at 09.14.22.png|WhatsApp Image 2024-01-06 at 18.22.10.jpeg|backup.tar.gz=88000|notes.txt=2|notes (old).txt=2|IMG_4471 - Copy.jpg",
  );
  mess(
    "homes/mark/Downloads",
    "setup (1).exe=48000|setup (2).exe=52000|asdfgh.zip=31000|IMG_9912.HEIC|statement-march.pdf|e-ticket_7731920.pdf|manual_EN_DE_FR.pdf|New folder/New folder (2)/recipe pancakes.docx|New folder/New folder (2)/todo.txt=1|New folder/unknown.pdf|Unconfirmed 48213.crdownload=410000|song.mp3=7400|song (1).mp3=6900",
  );
  mess(
    "homes/mark/Desktop",
    "stuff/cv_mark_OLD.doc|stuff/cv_mark_new2.docx|stuff/wifi.txt=1|print this!!.pdf|New Text Document.txt=1",
  );
  const PHONE = "homes/mark/Drive/Backup old phone/DCIM";
  mess(
    PHONE,
    "100APPLE/IMG_0001.JPG|100APPLE/IMG_0002.JPG|100APPLE/IMG_0003.MOV=64000|100APPLE/IMG_0003.AAE=2|Screenshots/Screenshot_20210704-101500.png",
  );
  for (let i = 0; i < 12; i++) {
    const p = ph[i * 11 + 5];
    copy(p, `${PHONE}/Camera/${split(p)[1]}`, 900);
  }
  copy("homes/anna/Drive/Documents/Employment contract.docx", "homes/mark/Desktop/stuff/Employment contract (3).docx", 300);
  copy("homes/anna/Drive/Documents/Manual oven.docx", "homes/anna/Drive/Unsorted/USB stick/Manual oven - Copy.docx", 1000);
  copy("homes/anna/Drive/Documents/Thesis.pdf", "homes/anna/Drive/Unsorted/USB stick/thesis_FINAL.pdf", 1000);
  copy("homes/mark/Downloads/setup (1).exe", "homes/anna/Drive/Unsorted/USB stick/setup.exe", 1000);
  for (const n of ["photo/2021/._IMG_0001.jpg", "photo/2022/desktop.ini", "homes/anna/Drive/Unsorted/USB stick/.Trashes.tmp"])
    add(n, 4 * KB, 700);
  add("homes/anna/Drive/Documents/~$ployment contract.docx", 162, 200);
  add("homes/mark/Downloads/movie.mkv.crdownload", 1.3 * GB, 250);
  [
    "photo/2018/New folder",
    "homes/anna/Drive/Old projects/Sketches",
    "homes/anna/Drive/Old projects",
    "video/To edit",
    "homes/mark/Downloads/New folder (3)",
    "homes/mark/Desktop/New folder",
    "music/New folder",
  ].forEach(d => dirs.add(d));

  let setupDone = false,
    aiOn = false,
    aiUrl = "",
    scan = null,
    found = 0,
    search = { min_size: 1, folders: [] },
    nextPlan = 1,
    nextRun = 1,
    plans = [],
    runs = [];
  const log = [],
    set = {
      exclude: "docker",
      rules: DEMO_RULES,
      outline: DEMO_OUTLINE,
      jd_base: "homes/anna/Drive",
      quarantine: [Q],
      preview: false,
      updates: "1",
      schedule: "0",
      prefer: { prefer: "", prefer_in: [] },
      schedule_at: "03:00",
      schedule_folders: [],
      schedule_target: "",
    };
  let loginHint = true,
    password = "",
    code = false;
  const note = t => log.push(`${new Date().toLocaleString("sv")} INFO ${t}`);
  note("NAS Tidy started (demo)");
  const job = {
    name: null,
    running: false,
    done: 0,
    total: 0,
    message: "",
    error: null,
    finished: null,
    cancel: false,
    cancellable: false,
    warn: false,
  };
  const nextRunAt = () => {
    const [h, m] = set.schedule_at.split(":"),
      d = new Date();
    d.setHours(h, m, 0, 0);
    if (d < Date.now()) d.setDate(d.getDate() + 1);
    return d / 1000;
  };
  const fail = t => {
    throw new Error(t);
  };
  function start(name, total, seconds, step, end) {
    if (job.running) fail("Another job is running");
    Object.assign(job, {
      name,
      running: true,
      done: 0,
      total,
      message: "Starting…",
      error: null,
      finished: null,
      cancel: false,
      cancellable: true,
      warn: false,
    });
    const t0 = Date.now();
    note("Started: " + name);
    const timer = setInterval(() => {
      const to = Math.min(total, Math.ceil((total * (Date.now() - t0)) / 1000 / seconds));
      while (job.done < to && !job.cancel) {
        step(job.done);
        job.done++;
      }
      if (job.done >= total || job.cancel) {
        clearInterval(timer);
        end();
        job.running = false;
        job.finished = Date.now() / 1000;
        note(job.message);
      }
    }, 120);
    return job;
  }
  const inQ = p => p.split("/").slice(0, -1).includes(set.quarantine[0]) || p.split("/").includes(Q);
  const excluded = p =>
    set.exclude
      .split("\n")
      .map(x => x.trim())
      .filter(Boolean)
      .some(x => p === x || p.startsWith(x + "/"));
  const files = () => (scan ? [...disk.values()].filter(f => !inQ(f.path) && !excluded(f.path)) : []);
  const under = d => f => !d || f.path.startsWith(d + "/");
  const row = f => ({ path: f.path, size: f.size, mtime: f.mtime, kind: kindOf(split(f.path)[1]) });
  const sum = a => a.reduce((n, f) => n + f.size, 0),
    bySize = (a, b) => b.size - a.size;
  const allDirs = () => {
    const s = new Set(dirs);
    for (const p of disk.keys()) {
      const a = p.split("/");
      for (let i = 1; i < a.length; i++) s.add(a.slice(0, i).join("/"));
    }
    return s;
  };
  const folder = (t, need) => {
    const p = (t || "")
      .trim()
      .replace(/\\/g, "/")
      .replace(/^\/volume\d+\//, "")
      .replace(/^\/+|\/+$/g, "");
    if (!p) return need ? fail(need) : "";
    const all = [...allDirs()],
      top = p.split("/")[0],
      tops = [...new Set(all.map(d => d.split("/")[0]))].sort();
    if (!tops.some(x => same(x) === same(top))) fail(tr("plans.no_shared_folder_use", { folder: top, folders: tops.join(", ") }));
    return all.find(d => same(d) === same(p)) || p;
  };
  const scoped = (t, what) => {
    const s = folder(t, what);
    const r = files().filter(under(s));
    if (!r.length) fail(tr(allDirs().has(s) ? "plans.no_files_if_folder" : "plans.folder_doesnt_exist", { folder: s }));
    return [s, r.sort((a, b) => (a.path < b.path ? -1 : 1))];
  };

  const COPY =
    /(\s*[-–]\s*(copy|kopie|copie|copia|kopija|копија)(\s*\(\d+\))?|\s*\((copy|copia|kopija)\)|\s*\([1-9]\d?\)|\s+copy(\s+\d+)?|\s+kopija\s+\d+)$/i;
  const CAMERA = /^((IMG|VID|MVI|DSC|PXL)[ _-]?\d|P\d{7})/i;
  const findDate = n => {
    let m = n.match(/(20\d\d)[-_.]?(0[1-9]|1[0-2])[-_.]?([0-2]\d|3[01])(?!\d)/);
    if (m) return `${m[1]}-${m[2]}-${m[3]}`;
    m = n.match(/([0-2]?\d|3[01])\.\s?(0?[1-9]|1[0-2])\.\s?(20\d\d)/);
    return m ? `${m[3]}-${pad(m[2])}-${pad(m[1])}` : null;
  };
  const dateOf = f => findDate(split(f.path)[1]) || new Date(f.mtime * 1000).toLocaleDateString("sv");
  const clean = s =>
    s
      .replace(COPY, "")
      .replace(COPY, "")
      .replace(/^(copy of|kopija od)\s+/i, "")
      .replace(/_/g, " ")
      .replace(/\s+/g, " ")
      .trim() || s;
  const fill = (t, f, x = {}) => {
    const [d, n] = split(f.path),
      date = dateOf(f),
      [y, m, dd] = date.split("-"),
      v = { date, yyyy: y, mm: m, dd, kind: kindOf(n), ext: splitName(n)[1], parent: split(d)[1], ...TAGS[n], ...x };
    return t.replace(/\{(\w+)\}/g, (a, k) => v[k] ?? a);
  };

  const foldersIn = (list, s) => {
    const out = {};
    for (const f of list) {
      const [d, ...rest] = f.path.slice(s.length + 1).split("/");
      if (rest.length) (out[`${s}/${d}`] ??= []).push(f);
    }
    return out;
  };
  function builder() {
    let numbered = 0;
    const ops = [],
      taken = new Set(),
      skipped = [],
      names = new Set([...disk.keys()].map(same));
    return {
      ops,
      skipped,
      renamed: () => numbered,
      whole(src, to, list) {
        if (list.some(f => /\/(package\.json|\.git)(\/|$)/.test(f.path)))
          return skipped.push(`${src}: ${tr("plans.folder_has_project")}`);
        const all = allDirs();
        let dst = to;
        for (let i = 2; all.has(dst); i++) dst = `${to} (${i})`;
        list.forEach(f => this.move(f, dst + f.path.slice(src.length)));
        [...all]
          .filter(d => d === src || d.startsWith(src + "/"))
          .sort((a, b) => b.length - a.length)
          .forEach(d => ops.push({ op: "rmdir", src: null, dst: d }));
      },
      move(f, dst, o = {}) {
        if (dst === f.path) return false;
        if ((f.path.split("/")[0] === "gdrive") !== (dst.split("/")[0] === "gdrive")) {
          skipped.push(`${f.path}: ${tr("common.files_cant_moved_into")}`);
          return false;
        }
        if ((names.has(same(dst)) && same(dst) !== same(f.path)) || taken.has(same(dst))) {
          if (o.skip) {
            skipped.push(`${f.path}: a file with the new name already exists`);
            return false;
          }
          const [d, n] = split(dst),
            [st, e] = splitName(n);
          let i = 2;
          while (names.has(same((dst = `${d}/${st} (${i})${e ? "." + e : ""}`))) || taken.has(same(dst))) i++;
        }
        numbered += split(dst)[1] !== split(f.path)[1];
        taken.add(same(dst));
        ops.push({ op: "move", src: f.path, dst, size: f.size, note: o.note || null });
        return true;
      },
    };
  }
  function save(kind, title, b, extra = {}) {
    const s = {
      moves: b.ops.filter(o => o.op === "move").length,
      folders: b.ops.filter(o => o.op === "mkdir").length,
      removed: b.ops.filter(o => o.op === "rmdir").length,
      bytes: b.ops.reduce((n, o) => n + (o.size || 0), 0),
      skipped: b.skipped.length,
      skipped_examples: b.skipped,
      ...extra,
    };
    if (!b.ops.length) return { plan_id: null, summary: s };
    if (kind !== "quarantine") {
      const old = plans.filter(p => p.kind === kind && p.status === "draft" && p.title === title);
      old.forEach(p => (p.status = "discarded"));
      s.replaced = old.map(p => p.id);
    }
    const p = {
      id: nextPlan++,
      created: Date.now() / 1000,
      kind,
      title,
      status: "draft",
      summary: s,
      applied: null,
      ops: b.ops.map((o, seq) => ({
        seq,
        status: "pending",
        error: null,
        src: null,
        size: null,
        note: null,
        ...o,
        quarantine: o.op === "move" && inQ(o.dst) ? set.quarantine[0] : null,
      })),
    };
    plans.unshift(p);
    return { plan_id: p.id, kind, summary: s };
  }
  const selected = p => {
    const out = p.ops.filter(o => o.op === "move" && o.status === "left out");
    return {
      ...p.summary,
      moves: p.summary.moves - out.length,
      bytes: p.summary.bytes - out.reduce((n, o) => n + (o.size || 0), 0),
    };
  };
  const counts = p => p.ops.reduce((c, o) => ((c[o.status] = (c[o.status] || 0) + 1), c), {});
  const trash = p => {
    const a = p.split("/"),
      n = a[0] === "homes" && a.length > 2 ? 2 : 1;
    return [...a.slice(0, n), set.quarantine[0], TODAY, ...a.slice(n)].join("/");
  };
  function sets(q) {
    const g = new Map(),
      inDir = f => !q.folders.length || q.folders.some(d => under(d)(f));
    if (!found) return [];
    for (const f of files())
      if (
        f.size >= q.min_size &&
        !["junk"].includes(kindOf(split(f.path)[1])) &&
        (!q.kind || kindOf(split(f.path)[1]) === q.kind) &&
        inDir(f)
      )
        g.has(f.h) ? g.get(f.h).push(f) : g.set(f.h, [f]);
    const SPARE = /(^|[^\p{L}\d])(copy|copies|kopija|kopije|backups?|old|stari|stara|staro)(?![\p{L}\d])/iu;
    const { prefer, prefer_in } = { ...set.prefer, ...q },
      wanted = f => prefer === "folder" && prefer_in.some(d => under(d)(f)),
      date = { oldest: 1, newest: -1 }[prefer] || 0;
    const rank = f => [
      ...(date ? [home(f.path) ? 1 : 0, date * f.mtime] : wanted(f) ? [0, home(f.path) ? 1 : 0] : [1, 0]),
      home(f.path) ? 1 : 0,
      COPY.test(splitName(split(f.path)[1])[0]) ? 1 : 0,
      /\/(downloads|desktop|unsorted)\//i.test("/" + f.path) ? 1 : 0,
      SPARE.test(split(f.path)[0]) ? 1 : 0,
      f.mtime,
    ];
    return [...g]
      .filter(([, a]) => a.length > 1)
      .map(([hash, a]) => {
        const r = a
          .map(f => [f, rank(f)])
          .sort((x, y) => {
            for (let i = 0; i < 7; i++) if (x[1][i] !== y[1][i]) return x[1][i] - y[1][i];
            return 0;
          });
        const list = r.map(x => row(x[0])),
          keep = r[0][0].path;
        return {
          hash: String(hash),
          size: a[0].size,
          count: a.length,
          wasted: a[0].size * (a.length - 1 - staying(list, keep).length),
          keep,
          skip: skipped.has(String(hash)),
          files: list,
        };
      })
      .sort((a, b) => b.wasted - a.wasted);
  }
  const home = p => (p.startsWith("homes/") && p.split("/").length > 2 ? p.split("/")[1] : "");
  function staying(list, keep) {
    const mine = home(keep),
      out = [];
    if (mine)
      list.forEach(f => {
        const h = home(f.path);
        if (h && h !== mine && !out.some(p => home(p) === h)) out.push(f.path);
      });
    return out;
  }
  const skipped = new Set(),
    totals = a => {
      const on = a.filter(g => !g.skip);
      return {
        groups_total: a.length,
        chosen: on.filter(g => g.wasted).length,
        wasted_total: on.reduce((n, g) => n + g.wasted, 0),
      };
    };
  function quarantine(paths, title) {
    const chosen = new Set(paths),
      b = builder(),
      all = files();
    if (found)
      for (const p of [...chosen]) {
        const f = disk.get(p),
          same = f ? all.filter(x => x.h === f.h) : [];
        if (same.length > 1 && same.every(x => chosen.has(x.path))) chosen.delete(p);
      }
    for (const p of chosen) {
      const f = disk.get(p);
      if (!f) continue;
      const same = all.filter(x => x.h === f.h),
        kept = same.find(x => !chosen.has(x.path));
      b.move(f, trash(p), { note: found && kept ? `keeps ${kept.path}` : null });
    }
    return save("quarantine", title, b);
  }
  function rules(text) {
    return text
      .split("\n")
      .map((l, i) => [l.trim(), i + 1])
      .filter(([l]) => l && !l.startsWith("#"))
      .map(([l, n]) => {
        if (!l.includes("->")) fail(tr("plans.line_needs_between_type", { line: n }));
        const [a, ...r] = l.split("->"),
          to = r.join("->").trim().replace(/\\/g, "/");
        if (/^[a-z]:/i.test(to)) fail(tr("plans.not_folder_nas_tidy", { folder: to.split("/{")[0], example: "photo" }));
        if (!to) fail(tr("plans.line_no_folder_after", { line: n }));
        const t = a
          .split(",")
          .map(x => x.trim().toLowerCase().replace(/^\*\./, "."))
          .filter(Boolean);
        t.forEach(k => {
          if (!k.startsWith(".") && k !== "other" && k !== "*" && !KIND_EXT[k])
            fail(tr("plans.line_isnt_known_type", { line: n, type: k }));
        });
        for (const m of to.matchAll(/\{(\w*)\}/g))
          if (!["yyyy", "mm", "dd", "kind", "ext", "parent", "artist", "album"].includes(m[1]))
            fail(`Not allowed in a folder: {${m[1]}}`);
        return [t, to];
      });
  }
  function outline(text) {
    const nodes = [],
      errors = [],
      seen = new Set();
    let a, c;
    text.split("\n").forEach((raw, i) => {
      const l = raw.trim();
      if (!l || l[0] === "#") return;
      const [lab, kw = ""] = l.split("|"),
        label = lab.trim(),
        code = label.split(" ")[0],
        n = {
          label,
          code,
          keywords: kw
            .split(",")
            .map(k => k.trim().toLowerCase())
            .filter(Boolean),
          children: [],
        };
      if (seen.has(code)) return errors.push(tr("johnny.line_number_used_twice", { line: i + 1, number: code }));
      seen.add(code);
      if (/^\d0-\d9 ./.test(label)) {
        nodes.push((a = n));
        c = null;
      } else if (/^\d\d\.\d\d ./.test(label))
        c && code.slice(0, 2) === c.code
          ? c.children.push(n)
          : errors.push(tr("johnny.line_put_under_folder", { line: i + 1, name: label, group: code.slice(0, 2) }));
      else if (/^\d\d ./.test(label))
        a && code[0] === a.code[0]
          ? a.children.push((c = n))
          : errors.push(tr("johnny.line_put_under_folder_0_9", { line: i + 1, name: label, group: code[0] }));
      else errors.push(tr("johnny.line_needs_number_start", { line: i + 1, name: label }));
    });
    return { nodes, errors };
  }
  function ids(base) {
    const all = allDirs(),
      out = [],
      groups = {},
      mk = [];
    const { nodes, errors } = outline(set.outline);
    if (errors.length) fail(errors.slice(0, 3).join(" "));
    const put = (up, n) => {
      const ex = [...all].find(d => split(d)[0] === up && split(d)[1].startsWith(n.code + " "));
      const p = ex || up + "/" + n.label;
      if (!ex) mk.push(p);
      return p;
    };
    nodes.forEach(a => {
      const ap = put(base, a);
      a.children.forEach(c => {
        const cp = (groups[c.code] = put(ap, c));
        c.children.forEach(i => out.push({ ...i, path: put(cp, i) }));
      });
    });
    return { out, mk, groups };
  }
  function match(name, list) {
    const t = " " + plain(name).replace(/[^a-z0-9]+/g, " ") + " ";
    let best = null,
      top = 0;
    for (const i of list) {
      let s = 0;
      for (const k of i.keywords) {
        const w = plain(k).replace(/[^a-z0-9 ]/g, "");
        if (t.includes(" " + (w.length > 4 ? w.replace(/[aeiou]$/, "") : w + " "))) s += w.split(" ").length;
      }
      if (s > top) {
        top = s;
        best = i;
      }
    }
    return best;
  }
  function saveJd(b) {
    if (b.outline) {
      const e = outline(b.outline).errors;
      if (e.length) fail(e.slice(0, 3).join(" "));
      set.outline = b.outline;
    }
    set.jd_base = folder(b.base, tr("johnny.enter_main_folder"));
  }

  const changes = n => `${num(n)} change${n === 1 ? "" : "s"}`;
  function apply(p) {
    p.status = "applying";
    const todo = p.ops.filter(o => o.status === "pending");
    return start(
      "apply",
      todo.length,
      Math.min(5, 1.5 + todo.length / 60),
      i => {
        const o = todo[i];
        job.message = tr("plans.applying_plan", { id: p.id, n: i + 1, total: todo.length });
        if (o.op === "mkdir") {
          dirs.add(o.dst);
          o.status = "done";
        } else if (o.op === "rmdir") {
          dirs.delete(o.dst);
          o.status = "done";
        } else {
          const f = disk.get(o.src);
          if (!f) return Object.assign(o, { status: "skipped", error: tr("plans.file_isnt_any_more") });
          if (disk.has(o.dst)) return Object.assign(o, { status: "skipped", error: "there is a file with that name already" });
          disk.delete(o.src);
          f.path = o.dst;
          disk.set(o.dst, f);
          o.status = "done";
        }
      },
      () => {
        p.ops.forEach(o => {
          if (o.status === "pending") Object.assign(o, { status: "skipped", error: "you stopped the plan" });
        });
        p.status = "applied";
        p.applied = Date.now() / 1000;
        const c = counts(p);
        job.warn = !!c.skipped;
        runs.forEach(r =>
          r.rows.forEach(x => {
            if (x.plan_id === p.id) {
              const o = p.ops.find(o => o.src === x.path);
              x.status = o && o.status === "done" ? "applied" : "new";
              if (o && o.status === "done") {
                x.path = o.dst;
                [x.dir, x.name] = split(o.dst);
              }
            }
          }),
        );
        job.message = job.cancel
          ? tr("plans.plan_stopped_after_undo", { id: p.id, changes: changes(c.done || 0) })
          : `${tr("plans.plan_applied", { id: p.id })} · ${tr("plans.changes_made", { n: c.done || 0 })}${c.skipped ? ` · ${num(c.skipped)} skipped` : ""}`;
      },
    );
  }
  function undo(p) {
    p.status = "undoing";
    const todo = p.ops.filter(o => o.status === "done").reverse(),
      newer = new Map();
    let first = null;
    plans
      .filter(q => q.status === "applied" && q.applied > p.applied)
      .forEach(q => q.ops.forEach(o => o.status === "done" && [o.src, o.dst].forEach(x => newer.set(x, q.id))));
    return start(
      "undo",
      todo.length,
      Math.min(5, 1.5 + todo.length / 60),
      i => {
        const o = todo[i];
        job.message = tr("plans.undoing_plan", { id: p.id, n: i + 1, total: todo.length });
        if (o.op === "mkdir") dirs.delete(o.dst);
        else if (o.op === "rmdir") dirs.add(o.dst);
        else {
          const n = newer.get(o.dst) || newer.get(o.src),
            f = disk.get(o.dst);
          if (n) {
            first = n;
            o.error = `undo plan #${n} first`;
            return;
          }
          if (!f || disk.has(o.src)) {
            o.error = tr("plans.cant_undo_file_isnt");
            return;
          }
          disk.delete(o.dst);
          f.path = o.src;
          disk.set(o.src, f);
        }
        o.status = "undone";
        o.error = null;
      },
      () => {
        const left = counts(p).done || 0;
        p.status = left ? "applied" : "undone";
        job.warn = !!left;
        if (!left)
          runs.forEach(r =>
            r.rows.forEach(x => {
              if (x.plan_id === p.id) {
                const o = p.ops.find(o => o.dst === x.path);
                if (o) {
                  x.path = o.src;
                  [x.dir, x.name] = split(o.src);
                }
                x.status = "new";
                x.plan_id = null;
              }
            }),
          );
        job.message = left
          ? job.cancel
            ? tr("plans.undo_stopped_left_select", { changes: changes(left) })
            : `${tr("plans.plan_partly_undone_couldnt", { id: p.id, changes: changes(left) })} · ${first ? tr("plans.undo_first_then_try", { plans: `#${first}` }) : tr("plans.plan_shows_why")}`
          : tr("plans.plan_undone", { id: p.id });
      },
    );
  }
  const plan = id => plans.find(p => p.id === +id && p.status !== "discarded") || fail(tr("plans.plan_doesnt_exist_any_more"));
  const settings = () => ({
    ...set,
    language: "en",
    languages: ["en"],
    not_found: set.exclude
      .split("\n")
      .map(x => x.trim())
      .filter(x => x && x !== "docker" && !allDirs().has(x)),
    default_rules: DEMO_RULES,
    default_outline: DEMO_OUTLINE,
  });
  const again = b => password && b.current !== password && fail(tr("login.current_password_wrong"));
  const need = () => scan || fail(tr("overview.run_scan_see"));

  const md = { source: "", id: "", id_style: "plex", keep_names: false, data: null, rows: [], scopes: [], kind: "" };
  const SOURCES = [
    [
      "imdb",
      "IMDb",
      ["movie", "show"],
      false,
      "Information courtesy of IMDb (https://www.imdb.com). Used with permission. For personal, non-commercial use only.",
    ],
    [
      "tmdb",
      "TMDB",
      ["movie", "show"],
      true,
      "This application uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by TMDB.",
    ],
    ["tvdb", "TheTVDB", ["movie", "show"], true, "Metadata provided by TheTVDB (https://thetvdb.com)."],
    ["tvmaze", "TVmaze", ["show"], false, "TV data from TVmaze (www.tvmaze.com), CC BY-SA."],
    ["omdb", "OMDb", ["movie", "show"], true, "Data from OMDb (www.omdbapi.com), CC BY-NC 4.0."],
  ];
  const epOf = p => {
    const n = split(p)[1],
      d = plain(split(p)[0]),
      sx = n.match(/s(\d\d)e(\d\d)(?:-?e?(\d\d)(?!\d))?/i) || n.match(/(\d)x(\d\d)/),
      t = n.match(/\dx\d\d - (.+)\.\w+$/);
    if (sx) return { s: +sx[1], e: [+sx[2], ...(sx[3] ? [+sx[3]] : [])], t: t ? t[1] : "" };
    return { s: +(d.match(/season (\d+)/) || [0, 1])[1], e: [+n.match(/(\d+)(?=\.| )/)[1]], t: "" };
  };
  const chosen = r => (r.matches || []).find(m => m[3] === r.match);
  const nameOf = r => {
    const m = chosen(r);
    return (m ? m[0] : r.title).replace(/\s*:\s*/g, " - ") + (m || r.year ? ` (${m ? m[2] : r.year})` : "");
  };
  const tagOf = r => {
    const m = chosen(r);
    if (!m || !md.id) return "";
    const [k, v] = m[4] && md.id === "tvdb" ? ["tvdb", m[4]] : ["imdb", m[3]];
    return md.id_style === "plex" ? ` {${k}-${v}}` : ` [${k}id-${v}]`;
  };
  const partOf = n => {
    const cd = n.match(/[ ._]cd(\d)/i);
    return cd ? ` - cd${cd[1]}` : /\.extended\./i.test(n) ? " - Extended" : /directors cut/i.test(n) ? " - Director's Cut" : "";
  };
  const ending = n => n.match(/(\.(en|de|fr|es|hr|sr))?\.\w+$/)[0];
  const episodeName = (r, p) => {
    const x = r.eps[p] || r.eps[Object.keys(r.eps).find(v => p.startsWith(v.replace(/\.\w+$/, "")))];
    return [
      x.s,
      md.keep_names
        ? split(p)[1]
        : `${nameOf(r)} - S${pad(x.s)}E${x.e.map(pad).join("-E")}${x.t ? " - " + x.t : ""}${ending(split(p)[1])}`,
    ];
  };
  const mediaList = () => ({
    source: md.source,
    id: md.id,
    id_style: md.id_style,
    keep_names: md.keep_names,
    scopes: md.scopes,
    kind: md.kind,
    stale: md.rows.some(r => r.fs.some(p => !disk.has(p))),
    sources: SOURCES.map(([id, name, kinds, needs_key, credit]) => ({
      id,
      name,
      kinds,
      needs_key,
      key_url: "",
      has_key: false,
      credit,
      data: id === "imdb" ? md.data : null,
      download: id === "imdb" ? tr("movies.imdb_needs_title_list") : "",
    })),
    rows: md.rows.map(r => {
      const m = chosen(r),
        video = r.fs.filter(p => !/srt$/.test(p));
      return {
        id: r.id,
        kind: md.kind,
        title: r.title,
        year: r.year,
        use: r.use,
        match_id: r.match,
        confidence: r.confidence,
        reason: r.reason,
        new_title: m ? m[0] : null,
        new_year: m ? m[2] : null,
        matches: (r.matches || []).map(m => [m[3], m[1], m[0], m[2], `https://www.imdb.com/title/${m[3]}/`]),
        example: r.fs[0],
        count: video.length,
        places: new Set(video.map(p => split(p)[0])).size,
        seasons: md.kind !== "movie" ? [...new Set(video.map(p => r.eps[p].s))].sort() : [],
        folder: nameOf(r) + tagOf(r),
        into: MEDIA[md.kind][0],
        missing: missing(r),
      };
    }),
  });

  let hasFfmpeg = false;
  const similar = {},
    LIKE = { image: like, video: [["video/Family/2021 Wedding Anna and Mark.mp4", "homes/mark/Downloads/wedding small.mp4"]] },
    likes = kind => LIKE[kind].map(g => g.filter(p => disk.has(p))).filter(g => g.length > 1);
  const AIRED = {
    Dexter: Array(8).fill(12),
    Friends: [24, 24, 25],
    "Attack on Titan": [25, 12],
  };
  const missing = r => {
    const n = AIRED[r.title];
    if (!r.match || md.kind === "movie" || !n) return [];
    const have = Object.values(r.eps).flatMap(x => x.e.map(e => x.s * 1000 + e)),
      last = Math.max(...have),
      out = [];
    for (let s = Math.floor(Math.min(...have) / 1000); s <= Math.floor(last / 1000); s++) {
      const gaps = [];
      for (let e = 1; e <= n[s - 1]; e++) if (!have.includes(s * 1000 + e) && s * 1000 + e < last) gaps.push(e);
      if (gaps.length === n[s - 1]) {
        out.push(`Season ${s}`);
        continue;
      }
      while (gaps.length) {
        let k = 1;
        while (gaps[k] === gaps[0] + k) k++;
        out.push(`S${pad(s)}E${pad(gaps[0])}${k > 1 ? `-E${pad(gaps[k - 1])}` : ""}`);
        gaps.splice(0, k);
      }
    }
    return out;
  };
  const R = {
    "GET /api/status": () => ({
      shares: { homes: "/data/homes", music: "/data/music", photo: "/data/photo", video: "/data/video", gdrive: "gdrive:" },
      docker: true,
      last_scan: scan,
      setup: !scan && !setupDone,
      hashed: !!found,
      dupes_old: !!scan && scan.finished > found,
      dupes_note: "4 cloud files without checksum",
      gone: [],
      bad_names: [],
      denied: [],
      readonly: [],
      quarantine: set.quarantine[0],
      notice: "",
      version: DEMO_VERSION + " demo",
      job: { ...job },
      login_notice: loginHint && !password ? tr("login.anyone_network_can_open") : "",
      login: false,
      local: false,
      preview: set.preview,
      clouds: ["gdrive"],
      schedule: { next: set.schedule === "0" ? 0 : nextRunAt(), last: null },
    }),
    "GET /api/summary": () => {
      const a = files(),
        k = {};
      a.forEach(f => {
        const x = (k[kindOf(split(f.path)[1])] ??= { count: 0, bytes: 0 });
        x.count++;
        x.bytes += f.size;
      });
      return {
        files: a.length,
        bytes: sum(a),
        trash_bytes: plans
          .filter(p => p.kind === "quarantine" && ["applied", "deleted"].includes(p.status))
          .reduce((n, p) => n + sum(p.ops.filter(o => o.status === "done")), 0),
        trash: [...new Set([...disk.values()].filter(f => inQ(f.path)).map(f => f.path.replace(/(_to_delete).*/, "$1")))].sort(),
        kinds: Object.entries(k)
          .map(([kind, v]) => ({ kind, ...v }))
          .sort((a, b) => b.bytes - a.bytes),
      };
    },
    "POST /api/scan": () => {
      const n = [...disk.values()].filter(f => !inQ(f.path) && !excluded(f.path));
      return start(
        "scan",
        n.length,
        2.5,
        i => (job.message = tr("scan.scanning_files_found_now", { n: i + 1, folder: split(n[i].path)[0] })),
        () => {
          if (job.cancel) return (job.message = "Scan stopped");
          scan = { finished: Date.now() / 1000, files: n.length, bytes: sum(n) };
          job.message = tr("scan.scan_finished_files_found", { n: n.length });
        },
      );
    },
    "POST /api/similar/find": q => {
      need();
      const kind = q.kind || "image",
        n = files().filter(f => kindOf(split(f.path)[1]) === kind).length,
        step = kind === "image" ? "duplicates.step_1_2_looking" : "duplicates.step_1_2_measuring",
        end = kind === "image" ? "duplicates.groups_similar_photos_found" : "duplicates.groups_similar_videos";
      return start(
        "similar",
        n,
        3,
        i => (job.message = tr(step, { n: i + 1, total: n })),
        () => {
          if (!job.cancel) similar[kind] = true;
          job.message = job.cancel ? tr("duplicates.stopped_what_read_far") : tr(end, { n: likes(kind).length });
        },
      );
    },
    "POST /api/ffmpeg/install": () =>
      start(
        "ffmpeg",
        24,
        2,
        () => (job.message = tr("ffmpeg.downloading")),
        () => {
          hasFfmpeg = true;
          job.message = tr("ffmpeg.installed");
        },
      ),
    "GET /api/similar": q => {
      const kind = q.kind || "image",
        a = similar[kind] ? likes(kind) : [],
        o = +q.offset || 0;
      return {
        searched: !!similar[kind],
        ready: kind === "image" || hasFfmpeg,
        size: 24 * MB,
        total: a.length,
        groups: a.slice(o, o + (+q.limit || 20)).map(g =>
          g.map(p => ({
            path: p,
            size: disk.get(p).size,
            mtime: disk.get(p).mtime,
            pixels: kind === "video" ? (/small/.test(p) ? "640x360" : "3840x2160") : /WA\d/.test(p) ? "1600x1200" : "4000x3000",
            seconds: 912,
          })),
        ),
      };
    },
    "POST /api/dupes/find": (q, b) => {
      need();
      search = { min_size: 1, folders: [], ...b };
      const n = files().length;
      return start(
        "duplicates",
        n,
        4,
        i => (job.message = tr("scan.step_2_2_comparing", { n: i + 1, total: n })),
        () => {
          if (!job.cancel) found = Date.now() / 1000;
          job.message = job.cancel ? "Duplicate search stopped" : "Duplicate search done";
        },
      );
    },
    "GET /api/dupes": q => {
      const a = sets({ ...q, ...search }),
        o = +q.offset || 0;
      return {
        ...totals(a),
        search,
        ...set.prefer,
        groups: a.slice(o, o + (+q.limit || 50)),
      };
    },
    "PUT /api/dupes/prefer": (q, b) => (set.prefer = b),
    "POST /api/dupes/skip": (q, b) => {
      skipped[b.skip ? "add" : "delete"](b.hash);
      return totals(sets({ ...b, ...search }));
    },
    "GET /api/browse": q => {
      const t = same(q.text || ""),
        up = t.includes("/") ? t.slice(0, t.lastIndexOf("/")) : "",
        all = [...allDirs()].filter(d => !inQ(d + "/x")).sort();
      return {
        folders: all
          .filter(
            d =>
              same(split(d)[0]) === up ||
              (t && same(split(d)[0]) === t) ||
              (t.length > 2 && !t.includes("/") && same(split(d)[1]).includes(t)),
          )
          .slice(0, 60),
      };
    },
    "GET /api/folders": q => {
      const m = {},
        out = { path: q.path || "", folders: [], loose_files: 0, loose_bytes: 0 },
        cut = q.path ? q.path.length + 1 : 0;
      files()
        .filter(under(q.path))
        .forEach(f => {
          const r = f.path.slice(cut),
            i = r.indexOf("/");
          if (i < 0) {
            out.loose_files++;
            out.loose_bytes += f.size;
          } else {
            const x = (m[r.slice(0, i)] ??= { count: 0, bytes: 0 });
            x.count++;
            x.bytes += f.size;
          }
        });
      out.folders = Object.entries(m)
        .map(([name, v]) => ({ name, path: (q.path ? q.path + "/" : "") + name, ...v }))
        .sort((a, b) => b.bytes - a.bytes);
      return out;
    },
    "GET /api/large": q =>
      files()
        .filter(under(q.path))
        .map(row)
        .filter(f => !q.kind || f.kind === q.kind)
        .sort(bySize)
        .slice(0, 100),
    "GET /api/old": q => {
      const a = files()
        .filter(under(q.path))
        .filter(f => f.mtime < NOW - q.years * 365.25 * DAY)
        .sort(bySize);
      return { count: a.length, bytes: sum(a), files: a.slice(0, 300).map(row) };
    },
    "GET /api/junk": q => {
      const a = files()
        .filter(under(q.path))
        .map(row)
        .filter(f => f.kind === "junk");
      return { count: a.length, bytes: sum(a), files: a };
    },
    "GET /api/empty": q => {
      const a = [...dirs].filter(
        d => (!q.path || d.startsWith(q.path + "/")) && !/\/\d\d(\.\d\d|-\d9)? /.test("/" + split(d)[0] + "/" + split(d)[1]),
      );
      return { count: a.length, folders: a };
    },
    "POST /api/plans/empty-dirs": (q, b) => {
      const a = R["GET /api/empty"]({ path: b.scope }).folders;
      return save("cleanup", tr("plans.remove_empty_folders", { folder: b.scope || "/" }), {
        ops: a.sort((x, y) => y.length - x.length).map(dst => ({ op: "rmdir", dst })),
        skipped: [],
      });
    },
    "GET /api/settings": settings,
    "PUT /api/settings": (q, b) => {
      if ("quarantine" in b) {
        const n = b.quarantine.trim();
        if (!n || /[\/\\:*?"<>|]/.test(n) || n[0] === ".") fail(tr("plans.cant_used_folder_name", { name: n }));
        if (n !== set.quarantine[0]) set.quarantine = [n, ...set.quarantine.filter(x => x !== n)];
      }
      for (const k of ["exclude", "rules", "outline"]) if (k in b) set[k] = b[k];
      if ("jd_base" in b) set.jd_base = folder(b.jd_base);
      if (b.setup) setupDone = b.setup === "done";
      if ("preview" in b) set.preview = b.preview === "1";
      for (const k of ["updates", "schedule", "schedule_at", "schedule_folders", "schedule_target"]) if (k in b) set[k] = b[k];
      if (b.auto_update === "1") fail(tr("updates.with_docker"));
      if (b.login_hint) loginHint = false;
      note("Settings changed");
      return settings();
    },
    "GET /api/updates": () => ({
      installed: DEMO_VERSION,
      latest: DEMO_VERSION,
      notes: "",
      page: "https://github.com/Trawis/nas-tidy/releases/latest",
      checked: Date.now() / 1000,
      newer: "",
      method: "docker",
      problem: tr("updates.with_docker"),
      previous: "",
      result: {},
    }),
    "POST /api/updates/check": () => R["GET /api/updates"](),
    "GET /api/login/settings": () => ({
      on: !!password,
      password: !!password,
      fixed: false,
      code,
      local: false,
      service: null,
      accounts: [],
    }),
    "PUT /api/login/password": (q, b) => {
      again(b);
      if (b.password && b.password.length < 4) fail(tr("login.new_password_needs_least"));
      password = b.password;
      code &&= !!password;
      return R["GET /api/login/settings"]();
    },
    "POST /api/login/code": () => ({ secret: DEMO_SECRET, url: "#", qr: DEMO_QR }),
    "PUT /api/login/code": (q, b) => {
      again(b);
      if (b.secret && !/^\d{3} ?\d{3}$/.test(b.code || "")) fail("6 digits, any in the demo");
      code = !!b.secret;
      return R["GET /api/login/settings"]();
    },
    "POST /api/login/accounts": () => fail("Not in the demo"),
    "GET /api/preview": q => {
      const f = disk.get(q.path) || fail("File gone, scan again"),
        n = split(f.path)[1],
        k = kindOf(n),
        about = { size: f.size, mtime: f.mtime };
      if (k === "image") return { type: "image", ...about };
      const text = {
        document: `${splitName(n)[0]}\n\nMade-up file. The app shows the PDF or the text`,
        video: "Made-up file. The app plays the video",
        audio: "Made-up file. The app plays the song",
        other: /srt$/.test(n)
          ? "1\n00:00:01,000 --> 00:00:03,500\nGood morning.\n\n2\n00:00:04,000 --> 00:00:06,000\nGood morning, come in."
          : "",
      }[k];
      return text ? { type: "text", text, ...about } : { type: "", ...about };
    },
    "POST /api/access": () =>
      ["homes/anna", "homes/mark", "music", "photo", "video", "gdrive"].map(f => ({ folder: f, problem: null })),
    "GET /api/log": () => ({ text: log.join("\n") }),
    "POST /api/plans/quarantine": (q, b) => quarantine(b.paths || [], b.title),
    "POST /api/plans/dupes-auto": (q, b) => {
      const keep = new Set(b.keep),
        out = [];
      for (const g of sets(b))
        if (!g.skip) {
          const k = (g.files.find(f => keep.has(f.path)) || { path: g.keep }).path;
          const stay = staying(g.files, k);
          g.files.forEach(f => f.path !== k && !stay.includes(f.path) && out.push(f.path));
        }
      return quarantine(out, tr("common.duplicates"));
    },
    "POST /api/plans/organize": (q, b) => {
      const r = rules(set.rules);
      if (!r.length) fail("Folder required");
      let [s, a] = scoped(b.scope, "Folder required");
      const to = folder(b.target) || s,
        x = builder(),
        un = [],
        mixed = [],
        broken = new Set(),
        how = b.subfolders || "leave",
        whole = how === "whole" ? foldersIn(a, s) : {},
        ruleOf = f => {
          const n = split(f.path)[1];
          return r.find(([t]) => t.includes(kindOf(n)) || t.includes("." + splitName(n)[1].toLowerCase()) || t.includes("*"));
        },
        homeOf = m => (m[1][0] === "/" ? m[1].slice(1) : `${to}/${m[1]}`).split("/{")[0],
        homes = r.map(homeOf).filter(h => h.startsWith(s + "/")),
        sorted = d => homes.some(h => same(d + "/").startsWith(same(h + "/")));
      let untagged = 0;
      for (const [d, list] of Object.entries(whole)) {
        if (sorted(d) || homes.some(h => h.startsWith(d + "/"))) continue;
        const votes = {};
        list
          .filter(f => kindOf(split(f.path)[1]) !== "junk")
          .forEach(f => {
            const m = ruleOf(f),
              k = m ? homeOf(m) : "";
            votes[k] = (votes[k] || 0) + 1;
          });
        const [top, n] = Object.entries(votes).sort((p, q) => q[1] - p[1])[0] || ["", 0];
        if (!top || n * 3 < Object.values(votes).reduce((p, q) => p + q, 0) * 2) mixed.push(split(d)[1]);
        else if (same(`${top}/${split(d)[1]}`) !== same(d)) x.whole(d, `${top}/${split(d)[1]}`, list);
      }
      if (how === "leave" || how === "whole") a = a.filter(f => split(f.path)[0] === s);
      if (!a.length && !Object.keys(whole).length) fail(tr("plans.only_subfolders", { folder: s }));
      for (const f of a) {
        const n = split(f.path)[1],
          k = kindOf(n),
          e = "." + splitName(n)[1].toLowerCase();
        if (k === "junk" || f.path.includes("/Projects/web/")) continue;
        const m = r.find(([t]) => t.includes(k) || t.includes(e) || t.includes("*")),
          d = split(f.path)[0];
        if (m && how === "path" && d !== s) {
          if (!sorted(d)) x.move(f, `${homeOf(m)}${d.slice(s.length)}/${n}`);
          continue;
        }
        if (m && d !== s) broken.add(d);
        if (m && /\{artist\}/.test(m[1]) && !TAGS[n]) {
          untagged++;
          continue;
        }
        m ? x.move(f, m[1][0] === "/" ? `${fill(m[1].slice(1), f)}/${n}` : `${to}/${fill(m[1], f)}/${n}`) : un.push(f.path);
      }
      return save("organize", `Organize ${s}`, x, {
        unmatched: un.length,
        unmatched_examples: un,
        split: broken.size,
        notes: [
          ...(mixed.length ? [tr("plans.mixed_folders_stay", { n: mixed.length, names: mixed.join(", ") })] : []),
          ...(allDirs().has(to) ? [] : [tr("plans.new_folder_2", { folder: to })]),
          ...(untagged ? [tr("plans.files_no_artist_tags", { n: untagged })] : []),
          ...(x.renamed() ? [tr("plans.files_get_number", { n: x.renamed() })] : []),
        ],
      });
    },
    "POST /api/plans/rename": (q, b) => {
      for (const m of b.pattern.matchAll(/\{(\w*)\}/g))
        if (!["name", "orig", "date", "yyyy", "mm", "dd", "kind", "ext", "parent"].includes(m[1]))
          fail(tr("plans.cant_used_name", { name: m[1] }));
      if (!/\{(name|orig)\}/.test(b.pattern)) fail("Custom name without {name}");
      const [s, a] = scoped(b.scope, "Folder required"),
        x = builder(),
        same = [],
        find = b.find && new RegExp(b.find.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
      let camera = 0,
        changed = 0;
      const series = {};
      a.forEach(f => {
        const st = splitName(split(f.path)[1])[0],
          k = split(f.path)[0] + st.replace(/\s*\(\d+\)$/, "");
        if (/\(\d+\)$/.test(st)) series[k] = (series[k] || 0) + 1;
      });
      for (const f of a) {
        const [d, n] = split(f.path),
          [st0, e0] = splitName(n),
          e = (b.endings && REAL[n]) || e0,
          k = kindOf(n),
          st = find ? st0.replace(find, () => b.replace) : st0;
        if (["program", "code"].includes(k)) same.push(f.path);
        if (["junk", "program", "code"].includes(k) || (b.kinds?.length && !b.kinds.includes(k)) || (!b.recursive && d !== s))
          continue;
        if ((k === "image" || k === "video") && (CAMERA.test(st) || findDate(st))) {
          camera++;
          continue;
        }
        const inSeries = series[d + st.replace(/\s*\(\d+\)$/, "")] > 1,
          name = b.clean && !inSeries ? clean(st) : st,
          pat =
            b.pattern.includes("{date}") && (findDate(st) || /\b20\d\d[-.]\d\d\b|\b\d\d\.20\d\d\b/.test(st))
              ? "{name}"
              : b.pattern;
        const nn =
          fill(pat, f, { name, orig: st })
            .replace(/[<>:"\\|?*\/]/g, "-")
            .trim() + (e ? "." + e : "");
        if (nn === n) {
          same.push(f.path);
          continue;
        }
        if (/\{(date|yyyy|mm|dd)\}/.test(pat) && !findDate(n)) changed++;
        x.move(f, `${d}/${nn}`, { skip: true });
      }
      return save("rename", `Rename in ${s}`, x, {
        camera,
        same: same.length,
        same_examples: same,
        notes: changed
          ? [
              `${changed} file${changed === 1 ? " gets" : "s get"} the day of the last change as the date, because the name has none`,
            ]
          : [],
      });
    },
    "POST /api/jd/parse": (q, b) => outline(b.outline),
    "GET /api/jd/check": q => {
      const b = folder(q.base, tr("johnny.enter_main_folder")),
        pats = [/^\d0-\d9 ./, /^\d\d ./, /^\d\d\.\d\d ./];
      return [...allDirs()]
        .filter(d => split(d)[0] === b && split(d)[1] !== Q && !pats[0].test(split(d)[1]))
        .map(path => ({ path, problem: tr("johnny.name_should_look_like") }));
    },
    "POST /api/plans/jd-create": (q, b) => {
      saveJd(b);
      return save("jd-create", tr("johnny.create_johnny_decimal_folders", { folder: set.jd_base }), {
        ops: ids(set.jd_base).mk.map(dst => ({ op: "mkdir", dst })),
        skipped: [],
      });
    },
    "GET /api/jd/folders": q => {
      const base = folder(q.base, tr("johnny.enter_main_folder")),
        [s, a] = scoped(q.scope, "Folder required"),
        list = ids(base).out;
      return Object.entries(foldersIn(a, s))
        .filter(([d]) => !(base + "/").startsWith(d + "/") && !(s === base && /^\d0-\d9 /.test(split(d)[1])))
        .map(([path, f]) => ({
          path,
          name: split(path)[1],
          files: f.length,
          to: match(split(path)[1], list)?.code || "",
        }));
    },
    "POST /api/plans/jd-file": (q, b) => {
      saveJd(b);
      const { out: list, groups } = ids(set.jd_base),
        [s, a] = scoped(b.scope, "Folder required"),
        x = builder(),
        un = [],
        broken = new Set(),
        there = foldersIn(a, s),
        moved = Object.entries(b.folders || {}),
        next = {};
      for (const [d, code] of moved) {
        const id = list.find(i => i.code === code),
          name = split(d)[1];
        if (!id) {
          const used = [...allDirs()].filter(p => split(p)[0] === groups[code]).map(p => +split(p)[1].slice(3, 5) || 0);
          next[code] ??= Math.max(0, ...used, ...list.filter(i => i.code.startsWith(code + ".")).map(i => +i.code.slice(3)));
          next[code]++;
        }
        x.whole(d, id ? `${id.path}/${name}` : `${groups[code]}/${code}.${pad(next[code])} ${name}`, there[d]);
      }
      const top = a.filter(f => (b.recursive || split(f.path)[0] === s) && !moved.some(([d]) => f.path.startsWith(d + "/")));
      if (!top.length && !moved.length) fail(tr("plans.only_subfolders", { folder: s }));
      for (const f of top) {
        const n = split(f.path)[1];
        if (["junk", "program", "code", "audio", "video"].includes(kindOf(n)) || /\/\d\d\.\d\d /.test(f.path)) continue;
        const m = match(splitName(n)[0], list);
        m ? x.move(f, `${m.path}/${n}`) : un.push(f.path);
        if (m && split(f.path)[0] !== s) broken.add(split(f.path)[0]);
      }
      return save("jd-file", tr("johnny.sort_documents", { folder: s }), x, {
        unmatched: un.length,
        unmatched_examples: un,
        split: broken.size,
        notes: x.renamed() ? [tr("plans.files_get_number", { n: x.renamed() })] : [],
      });
    },
    "GET /api/ai/settings": () => ({
      llm_url: aiUrl,
      llm_model: "demo model",
      ai_send_snippets: "1",
      ai_thinking: "0",
      ai_snippet_chars: "1500",
      ai_batch_files: "12",
      llm_timeout: "180",
      llm_api_key_set: false,
      programs: [
        { id: "cli:claude", name: "Claude Code", sends_to: "Anthropic" },
        { id: "cli:codex", name: "Codex", sends_to: "OpenAI" },
      ],
    }),
    "PUT /api/ai/settings": (q, b) => {
      aiOn = true;
      if (b.llm_url) aiUrl = b.llm_url;
      return {};
    },
    "GET /api/ai/status": () => ({ configured: true, online: true, ready: true, model: "demo model", models: ["demo model"] }),
    "POST /api/ai/analyze": (q, b) => {
      if (job.running) fail("Another job is running");
      const [s, a] = scoped(b.scope, "Folder required"),
        list = ids(set.jd_base).out,
        all = a.filter(
          f =>
            !["junk", "program"].includes(kindOf(split(f.path)[1])) &&
            (!b.kinds?.length || b.kinds.includes(kindOf(split(f.path)[1]))),
        ),
        use = all.slice(0, b.limit);
      if (!use.length) fail(tr("ai.no_files_analyze_folder"));
      const run = {
        id: nextRun++,
        scope: s,
        model: "demo model",
        created: Date.now() / 1000,
        status: "running",
        files: use.length,
        done: 0,
        failed: 0,
        seconds: 0,
        error: null,
        notes: { snippets: true },
        rows: [],
      };
      runs.unshift(run);
      start(
        "AI analysis",
        use.length,
        Math.min(6, 2 + use.length / 20),
        i => {
          const f = use[i],
            [dir, name] = split(f.path),
            [st, ext] = splitName(name),
            m = match(st, list),
            c = clean(st),
            k = kindOf(name);
          job.message = `Analyzing: ${i + 1} of ${use.length} files done`;
          run.done++;
          run.seconds += 0.4;
          run.rows.push({
            id: run.id * 10000 + i,
            path: f.path,
            dir,
            name,
            ext,
            confidence: m ? 0.72 + ((i * 7) % 25) / 100 : 0.3 + ((i * 5) % 20) / 100,
            jd_id: m ? m.code : "",
            new_name: c === st ? "" : c,
            use_jd: false,
            use_name: false,
            status: "new",
            plan_id: null,
            stale: false,
            value: {
              description: m ? `Looks like: ${m.label.slice(6)}` : `${KIND_NAMES[k] || "File"}, no clear subject`,
              doc_type: k,
              language: "en",
              reason: m ? "words in the file name" : "",
              warnings: [],
            },
          });
        },
        () => {
          run.status = job.cancel ? "cancelled" : "done";
          job.message = `${tr(job.cancel ? "ai.analysis_stopped" : "ai.analysis_done")} · ${tr("ai.files_were_analyzed", { n: run.done })}`;
        },
      );
      return { run_id: run.id, files: use.length, total: all.length };
    },
    "GET /api/ai/runs": () => runs,
    "PATCH /api/ai/suggestions": (q, b) => {
      const rows = runs.flatMap(r => r.rows).filter(x => b.ids.includes(x.id) && ["new", "rejected"].includes(x.status));
      if ("new_name" in b && /[\/\\]/.test(b.new_name)) fail("suggested a path instead of a name");
      rows.forEach(x => {
        for (const k of ["use_jd", "use_name", "jd_id", "new_name", "status"]) if (k in b) x[k] = b[k];
        if (b.status === "rejected") x.use_jd = x.use_name = false;
      });
      return { updated: rows.length, rows: b.ids.length === 1 ? rows : [] };
    },
    "POST /api/job/cancel": () => {
      job.cancel = job.running;
      return job;
    },
    "GET /api/media": () => mediaList(),
    "PUT /api/media/settings": (q, b) => {
      if (b.source && !["imdb", "tvmaze"].includes(b.source)) fail("API key required, use IMDb in the demo");
      md.source = b.source;
      for (const k of ["id", "id_style", "keep_names"]) if (k in b) md[k] = b[k];
      return mediaList();
    },
    "POST /api/media/data": () =>
      start(
        "data",
        100,
        4,
        () => (job.message = tr("movies.downloading_title_list_imdb")),
        () => {
          if (!job.cancel) md.data = { date: Date.now() / 1000, size: 190e6 };
          job.message = job.cancel ? tr("movies.stopped_nothing_changed") : tr("movies.imdb_title_list_ready");
        },
      ),
    "DELETE /api/media/data": () => {
      md.data = null;
      return {};
    },
    "POST /api/media/read": (q, b) => {
      const all = b.scopes.length ? b.scopes.map(s => scoped(s, "Folder required")[0]) : fail("Folder required"),
        base = MEDIA[b.kind][0];
      let n = 0;
      md.rows = MEDIA[b.kind][1]
        .map(([fs, title, year, found, sure, why], i) => ({
          id: i + 1,
          fs: fs.map(f => `${base}/${f}`).filter(p => disk.has(p) && all.some(s => p.startsWith(s + "/"))),
          title,
          year,
          found,
          sure,
          why,
          use: sure ? 1 : 0,
          confidence: null,
          reason: sure ? null : why,
          match: null,
        }))
        .filter(r => r.fs.length);
      if (b.kind !== "movie")
        md.rows.forEach(r => (r.eps = Object.fromEntries(r.fs.filter(p => !/srt$/.test(p)).map(p => [p, epOf(p)]))));
      md.kind = b.kind;
      md.scopes = all;
      md.rows.forEach(r => (n += r.fs.filter(p => !/srt$/.test(p)).length));
      return { titles: md.rows.length, files: n, left: 0, left_why: [], left_examples: [] };
    },
    "POST /api/media/lookup": () => {
      if (!md.source) fail(tr("movies.choose_source_under_look"));
      if (md.source === "imdb" && !md.data) fail(tr("movies.download_title_list_first", { source: "IMDb" }));
      if (md.source === "tvmaze" && md.kind === "movie") fail(tr("movies.only_tv_shows_choose", { source: "TVmaze" }));
      const t = md.rows.filter(r => r.use);
      if (!t.length) fail("No title selected");
      return start(
        "lookup",
        t.length,
        1.5,
        i => {
          const r = t[i];
          job.message = tr("movies.looking_up_title", { n: i + 1, total: t.length, title: r.title });
          r.matches = r.found;
          r.match = r.found[0] && r.sure !== "Low" ? r.found[0][3] : null;
          r.confidence = r.sure || "Medium";
          r.reason = r.why;
          if (md.kind === "anime")
            Object.values(r.eps).forEach(x => x.s === 1 && x.e[0] > 25 && Object.assign(x, { s: 2, e: [x.e[0] - 25] }));
          r.use = r.sure === "High" ? 1 : 0;
        },
        () => (job.message = tr("movies.titles_sure_match", { n: t.filter(r => r.use).length, total: t.length })),
      );
    },
    "PATCH /api/media": (q, b) => {
      md.rows
        .filter(r => b.ids.includes(r.id))
        .forEach(r => {
          if ("use" in b) r.use = b.use ? 1 : 0;
          if ("path" in b) {
            const m = String(b.e).match(/^(\d{1,4})(?:-(\d{1,4}))?$/);
            if (!m || !/^\d{1,4}$/.test(b.s)) fail(tr("movies.enter_number_season_number"));
            r.eps[b.path] = { s: +b.s, e: m[2] ? [+m[1], +m[2]] : [+m[1]], t: "" };
            r.use = 1;
            if (!r.match) r.reason = "";
          }
          if ("title" in b || "year" in b) {
            const m = chosen(r),
              title = "title" in b ? b.title.trim() : m ? m[0] : r.title,
              year = "year" in b ? b.year : r.year;
            if (!title) fail("Title required");
            if (year && !/^(18|19|20)\d\d$/.test(year)) fail(tr("movies.isnt_year", { year }));
            Object.assign(r, { title, year: +year || null, match: null, matches: [], confidence: "Changed", reason: "", use: 1 });
          }
        });
      return { ok: true };
    },
    "POST /api/media/search": (q, b) => {
      const t = plain(b.text)
          .replace(/ ?\d{4}$/, "")
          .trim(),
        hits = [...FILMS, ...SHOWS, ...ANIME]
          .flatMap(f => f[3])
          .filter(m => t && (plain(m[0]).includes(t) || plain(m[1]).includes(t)));
      if (!hits.length) fail("Only in the demo: Dune, Friends");
      Object.assign(
        md.rows.find(r => r.id === b.id),
        { matches: hits, match: null, confidence: "Low", reason: tr("movies.titles_found_choose_one", { n: hits.length }) },
      );
      return { matches: hits.length };
    },
    "POST /api/media/choose": (q, b) => {
      const r = md.rows.find(r => r.id === b.id);
      Object.assign(r, {
        match: b.match || null,
        confidence: b.match ? "Picked" : null,
        reason: b.match ? "" : tr("movies.name_files_used"),
        use: 1,
      });
      return { ok: true };
    },
    "POST /api/media/plan": (q, b) => {
      const x = builder(),
        t = md.rows.filter(r => r.use),
        to = folder(b.target);
      if (!t.length) fail("No title selected");
      if (t.some(r => r.fs.some(p => !disk.has(p)))) fail(tr("movies.some_files_changed_since_list_created"));
      for (const r of t) {
        const root = `${to || MEDIA[md.kind][0]}/${nameOf(r)}${tagOf(r)}`;
        for (const p of r.fs) {
          if (md.kind === "movie")
            x.move(
              disk.get(p),
              `${root}/${md.keep_names ? split(p)[1] : nameOf(r) + tagOf(r) + partOf(split(p)[1]) + ending(split(p)[1])}`,
              {
                skip: true,
              },
            );
          else {
            const [s, n] = episodeName(r, p);
            x.move(disk.get(p), `${root}/Season ${pad(s)}/${n}`, { skip: true });
          }
        }
      }
      return save(
        "media",
        `${t.length} ${{ movie: "movies", show: "shows", anime: "anime" }[md.kind]} in ${md.scopes.length > 1 ? `${md.scopes.length} folders` : md.scopes[0]}`,
        x,
      );
    },
    "GET /api/plans": () =>
      plans
        .filter(p => !["discarded", "deleted"].includes(p.status))
        .map(({ ops, ...p }) => ({
          ...p,
          summary: selected({ ...p, ops }),
          counts: p.status === "draft" ? {} : counts({ ops }),
        })),
  };
  const M = [
    [
      /^GET \/api\/ai\/runs\/(\d+)$/,
      id => {
        const { rows, ...run } = runs.find(r => r.id === +id) || fail(tr("ai.analysis_doesnt_exist"));
        return {
          run,
          rows,
          ids: outline(set.outline)
            .nodes.flatMap(a => a.children.flatMap(c => c.children))
            .map(i => ({ code: i.code, label: i.label })),
        };
      },
    ],
    [
      /^POST \/api\/ai\/runs\/(\d+)\/plan$/,
      (id, q, b) => {
        const run = runs.find(r => r.id === +id),
          tick = run.rows.filter(x => x.status === "new" && (x.use_jd || x.use_name));
        if (!tick.length) fail("Nothing selected");
        const list = ids(b.base || set.jd_base).out,
          x = builder(),
          used = [];
        tick.forEach(r => {
          const f = disk.get(r.path);
          if (!f) return;
          const [d, n] = split(r.path),
            to = r.use_jd && r.jd_id ? list.find(i => i.code === r.jd_id).path : d;
          if (x.move(f, `${to}/${r.use_name && r.new_name ? r.new_name + (r.ext ? "." + r.ext : "") : n}`, { skip: r.use_name }))
            used.push(r);
        });
        const s = save("ai", `AI suggestions: ${used.length} files`, x);
        if (s.plan_id)
          used.forEach(r => {
            r.status = "planned";
            r.plan_id = s.plan_id;
          });
        return s;
      },
    ],
    [
      /^GET \/api\/plans\/(\d+)$/,
      (id, q) => {
        const p = plan(id),
          find = plain(q.find || "").trim(),
          hits = p.ops.filter(o => plain(`${o.src || ""} ${o.dst || ""}`).includes(find)),
          bad = o => (o.error || o.status === "skipped" ? 0 : 1),
          gone = p.kind === "quarantine" ? p.ops.filter(o => o.op === "move" && o.status === "done") : [];
        return {
          ...p,
          summary: selected(p),
          trash: [
            ...new Set(gone.map(o => o.dst.slice(0, o.dst.indexOf("/" + o.quarantine + "/") + 1 + o.quarantine.length))),
          ].sort(),
          counts: counts(p),
          newer:
            p.status === "applied"
              ? plans
                  .filter(
                    q =>
                      q.status === "applied" &&
                      q.applied > p.applied &&
                      q.ops.some(
                        o => o.op === "move" && o.status === "done" && p.ops.some(x => x.status === "done" && x.dst === o.src),
                      ),
                  )
                  .map(q => q.id)
              : [],
          stale: p.status === "draft" ? p.ops.filter(o => o.src && !disk.has(o.src)).length : 0,
          ...(find && { found: hits.length }),
          ops: hits
            .map(o => ({ ...o, stale: p.status === "draft" && !!o.src && !disk.has(o.src) }))
            .sort((a, b) => b.stale - a.stale || bad(a) - bad(b) || a.seq - b.seq)
            .slice(0, +q.limit || 500),
        };
      },
    ],
    [
      /^PATCH \/api\/plans\/(\d+)\/ops$/,
      (id, q, b) => {
        const p = plan(id);
        p.ops.forEach(o => {
          if (!b.seq || b.seq.includes(o.seq)) o.status = b.on ? "pending" : "left out";
        });
        return counts(p);
      },
    ],
    [
      /^POST \/api\/plans\/(\d+)\/apply$/,
      id => {
        const p = plan(id);
        if (p.status !== "draft" || job.running)
          fail(job.running ? "Another job is running" : `Plan #${id} is ${p.status}, not draft`);
        return apply(p);
      },
    ],
    [
      /^POST \/api\/plans\/(\d+)\/undo$/,
      id => {
        const p = plan(id);
        if (p.status !== "applied" || job.running)
          fail(job.running ? "Another job is running" : `Plan #${id} is ${p.status}, not applied`);
        return undo(p);
      },
    ],
    [
      /^GET \/api\/media\/(\d+)\/files$/,
      id => {
        const r = md.rows.find(r => r.id === +id);
        return {
          files: Object.keys(r.eps)
            .map(p => ({
              path: p,
              s: r.eps[p].s,
              e: r.eps[p].e.join("-"),
              to: `Season ${pad(r.eps[p].s)}/${episodeName(r, p)[1]}`,
            }))
            .sort((a, b) => a.s - b.s || a.e - b.e),
        };
      },
    ],
    [
      /^POST \/api\/plans\/(\d+)\/retry$/,
      id => {
        const p = plan(id),
          b = builder();
        b.ops.push(
          ...p.ops
            .filter(o => ["skipped", "error"].includes(o.status))
            .map(({ op, src, dst, size, note }) => ({ op, src, dst, size, note })),
        );
        return save(p.kind, `${p.title} · rest of #${p.id}`, b);
      },
    ],
    [
      /^DELETE \/api\/plans\/(\d+)$/,
      id => {
        const p = plan(id);
        if (p.status !== "draft") {
          p.status = "deleted";
          return { ok: true };
        }
        p.status = "discarded";
        runs.forEach(r =>
          r.rows.forEach(x => {
            if (x.plan_id === p.id) {
              x.status = "new";
              x.plan_id = null;
            }
          }),
        );
        return { ok: true };
      },
    ],
  ];
  return async (url, o = {}) => {
    await new Promise(r => setTimeout(r, 40));
    const [path, qs] = url.split("?"),
      key = `${o.method || "GET"} ${path}`,
      q = Object.fromEntries(new URLSearchParams(qs)),
      b = o.body ? JSON.parse(o.body) : {};
    let body,
      ok = true;
    try {
      const m = M.find(([r]) => r.test(key));
      body = R[key] ? R[key](q, b) : m ? m[1](key.match(m[0])[1], q, b) : fail("Not in the demo");
      body = structuredClone(body);
    } catch (e) {
      ok = false;
      body = { detail: e.message };
    }
    return { ok, status: ok ? 200 : 400, json: async () => body };
  };
})();
const demoPhoto = path => {
  path = demoLike[path.split("/").pop()] || path;
  let h = 7;
  for (const c of path
    .split("/")
    .pop()
    .replace(/ \(\d\)|\.\w+$/g, ""))
    h = (h * 31 + c.charCodeAt(0)) >>> 0;
  const sky = 185 + (h % 40),
    sun = 140 + ((h >> 4) % 520),
    hill = (h >> 9) % 160,
    land = 80 + ((h >> 13) % 70);
  return (
    "data:image/svg+xml," +
    encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 600" width="1600" height="1200"><rect width="800" height="600" fill="hsl(${sky} 65% 72%)"/><circle cx="${sun}" cy="170" r="62" fill="#ffe08a"/><path d="M0 ${380 - hill / 2} Q200 ${250 + hill} 400 ${390 - hill / 3} T800 ${330 + hill / 3} V600 H0z" fill="hsl(${land} 30% 45%)"/><path d="M0 470 Q260 ${390 + hill / 3} 520 480 T800 460 V600 H0z" fill="hsl(${land} 38% 32%)"/></svg>`,
    )
  );
};
