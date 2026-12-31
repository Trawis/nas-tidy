# How NAS Tidy decides

For each decision: the order of the questions, an example, and where the code is.

```mermaid
flowchart TD
  A(["Your files"])
  A --> B
  B["Scan: names, sizes, dates"]
  B --> C
  C["Index: one small database"]
  C --> D
  D["Seven tools suggest changes"]
  D --> D1["read content when needed"]
  D --> E
  E["Plan: a list of changes"]
  E --> F
  F{{"You check it. All right?"}}
  F -->|no| F1["nothing changes"]
  F -->|yes| G
  G["Apply, step by step"]
  G --> G1["skips what isn't safe"]
  G --> H
  H(["Journal of every step"])
  H --> H1["Undo puts files back"]
```

Tools: Duplicates, Similar photos, Organize, Rename, Movies & TV, Johnny.Decimal, AI. If set up, Movies & TV can ask a title service, and AI an AI model.

## Finding duplicates

Cheap checks first, full read last. Clouds: their own checksums.

```mermaid
flowchart TD
  A(["Every file in the chosen folders, no junk"])
  A --> B
  B{{"Another file with the same size?"}}
  B -->|no| B1["no duplicate"]
  B -->|yes| C
  C{{"In a software project, or a hard link?"}}
  C -->|yes| C1["left out"]
  C -->|no| D
  D{{"First and last 64 KB the same?"}}
  D -->|no| D1["no duplicate"]
  D -->|yes| E
  E{{"The whole content the same?"}}
  E -->|no| E1["no duplicate"]
  E -->|yes| F
  F(["A set of duplicates"])
```

| File | Size | Content | Result |
|---|---|---|---|
| `Documents/Report.pdf` | 5 KB | A | **duplicate** |
| `Downloads/Report (1).pdf` | 5 KB | A | **duplicate** |
| `Documents/Invoice.pdf` | 5 KB | B | different file |

Code: [`find_dupes`](../app/core.py), [`quick`](../app/storage/local.py), [`checksum`](../app/storage/local.py)

## Choosing the copy to keep

Top to bottom, first “yes” decides.

```mermaid
flowchart TD
  A(["A set of duplicates"])
  A --> B
  B{{"Only some in a backup or old folder?"}}
  B -->|yes| B1["the other one stays"]
  B -->|no| C
  C{{"Only some in one person's home?"}}
  C -->|yes| C1["the shared one stays"]
  C -->|no| D
  D{{"Some with fewer marks like #quot;(1)#quot; or #quot;Copy#quot;?"}}
  D -->|yes| D1["the cleanest name stays"]
  D -->|no| E
  E{{"Only some in Downloads, Desktop, Temp or Inbox?"}}
  E -->|yes| E1["the other one stays"]
  E -->|no| F
  F{{"Is one older?"}}
  F -->|yes| F1["the oldest stays"]
  F -->|no| G
  G(["The shortest path stays"])
```

| Copy | Result | Why |
|---|---|---|
| `Photos/Holiday/IMG_2041.jpg` | **stays** | no backup or download folder, original name |
| `Old backup/IMG_2041.jpg` | removed | in a backup folder |
| `Downloads/IMG_2041 (1).jpg` | removed | name looks like a copy |
| `Videos/Birthday.mp4` | **stays** | normal folder |
| `Descargas/Birthday.mp4` | removed | Spanish for Downloads |
| `Sauvegarde/Birthday.mp4` | removed | French for backup |

With another choice at **Keep**, the choice comes first. The chart above decides only what is still equal.

| Keep | Which copy stays |
|---|---|
| Suggested | The chart above |
| Oldest, newest | By the last change. A shared copy stays before one in a person's home |
| From folder | A copy in one of the chosen folders. Sets without one: the chart above |

Similar photos: the one with the most pixels is marked as best.

Code: [`dupe_groups`](../app/queries.py), [`is_spare`](../app/names.py)

## Similar photos

128-bit fingerprint per photo. Nothing is selected for you.

```mermaid
flowchart TD
  A(["A photo"])
  A --> B
  B["Make it tiny and grey: 9 × 8 and 8 × 9 points"]
  B --> C
  C{{"One plain area, or a page of text?"}}
  C -->|yes| C1["left out"]
  C -->|no| D
  D["Is each point brighter than the next? 128 bits"]
  D --> E
  E{{"10 or fewer bits different?"}}
  E -->|no| E1["not similar"]
  E -->|yes| F
  F(["A group, best photo first"])
```

| Two photos | Different bits | Result |
|---|---|---|
| Original and a smaller copy | 0 to 12 | **similar up to 10** |
| Two shots, 13 seconds apart | 15 to 18 | not similar |
| Two different photos | 43 or more | not similar |

Code: [`look`](../app/similar.py), [`group`](../app/similar.py)

## Similar videos

Same length first, then what 8 moments look like. Nothing is selected for you.

```mermaid
flowchart TD
  A(["A video"])
  A --> B
  B["Measure its length and size"]
  B --> C
  C{{"Another one as long, within 1 second or 0.2%?"}}
  C -->|no| C1["left out"]
  C -->|yes| D
  D["Take 8 pictures, spread over the video"]
  D --> E
  E["Fingerprint each one, as with photos"]
  E --> F
  F{{"3 or more usable? Dark or plain ones don't count"}}
  F -->|no| F1["left out"]
  F -->|yes| G
  G{{"3 of 4 pictures with 14 or fewer bits different?"}}
  G -->|no| G1["not similar"]
  G -->|yes| H
  H(["A group, best video first"])
```

| Two videos | Different bits per picture | Result |
|---|---|---|
| Original and a smaller, brighter or older format | 3, at most 24 | **similar** |
| Two scenes of one film, as long | 37 or more | not similar |

Code: [`look`](../app/videos.py), [`alike`](../app/videos.py)

## File date

For folders such as 2023/2023-07 and dates in names.

```mermaid
flowchart TD
  A(["A file"])
  A --> B
  B{{"Full date in the name?"}}
  B -->|yes| B1["use it"]
  B -->|no| C
  C{{"Date inside the photo or video?"}}
  C -->|yes| C1["use it"]
  C -->|no| D
  D{{"Date in Google's info file?"}}
  D -->|yes| D1["use it"]
  D -->|no| E
  E{{"Month in the name?"}}
  E -->|yes| E1["first day of the month"]
  E -->|no| F
  F(["Day of the last change"])
```

| File | Date | Found in |
|---|---|---|
| `2023-07-14 Invoice.pdf` | 2023-07-14 | the name |
| `Rechnung 14.07.2023.pdf` | 2023-07-14 | the name, day first |
| `IMG_3310.jpg` | 2022-05-02 | the photo |
| `Bank statement 2018-06.pdf` | 2018-06-01 | the name, month only |
| `Report May 2021.pdf` | 2021-05-01 | the name, month only |
| `Notes.txt` | 2025-11-21 | the last change |

Code: [`file_date`](../app/dates.py)

## File names

Own replacements first, then clean-up.

```mermaid
flowchart TD
  A(["A file"])
  A --> B
  B{{"Program, code, or a camera name?"}}
  B -->|yes| B1["keeps its name"]
  B -->|no| C
  C["Remove copy marks and underscores"]
  C --> D
  D{{"One of a series, like (1), (2), (3)?"}}
  D -->|yes| D1["the number stays"]
  D -->|no| E
  E["Add the date, if you want one"]
  E --> F
  F{{"Name taken?"}}
  F -->|yes| F1["skipped"]
  F -->|no| G
  G(["Rename"])
```

| File | New name |
|---|---|
| `Scan_0001 (1).pdf` | `Scan 0001.pdf` |
| `Meeting notes - Copy.docx` | `Meeting notes.docx` |
| `Report_copy.docx` | `Report.docx` |
| `Bericht - Kopie.docx` | `Bericht.docx` |
| `Rapport - Copie (2).docx` | `Rapport.docx` |
| `Informe (copia).docx` | `Informe.docx` |
| `Lecture (1).pdf`, `Lecture (2).pdf` | no change, a series |
| `IMG_2041.jpg` | no change, a camera name |

Code: [`clean_stem`](../app/names.py), [`_new_name`](../app/plans/make.py)

## Movies and shows

For the online lookup, off by default. Only “High” gets selected.

```mermaid
flowchart TD
  A(["Title and year in the name"])
  A --> B
  B{{"Found the same title?"}}
  B -->|no| B1["Medium or Low"]
  B -->|yes| C
  C{{"Year in the name?"}}
  C -->|no| C1["High only for a single show"]
  C -->|yes| D
  D{{"Year at most 1 off?"}}
  D -->|no| D1["Low"]
  D -->|yes| E
  E{{"Only one left, or one far better known?"}}
  E -->|no| E1["Medium"]
  E -->|yes| F
  F(["High: selected"])
```

| In the file name | Movies found | Confidence |
|---|---|---|
| Inception, 2010 | Inception (2010) | **High** |
| Heat, 1996 | Heat (1995), Heat (1986) | **High, 1 year off** |
| Dune, no year | Dune (2021), Dune (1984) | Medium, two movies |
| Avatar, 2015 | Avatar (2009) | Low, wrong year |

Code: [`judge`](../app/media/match.py)

## Existing subfolders

Organize with **Move whole**: the folder goes as one piece, or not at all.

```mermaid
flowchart TD
  A(["A subfolder"])
  A --> B
  B{{"Already in a target folder?"}}
  B -->|yes| B1["it stays"]
  B -->|no| C
  C["Count its files by target folder"]
  C --> D
  D{{"One target for two thirds of them?"}}
  D -->|no| D1["mixed, it stays"]
  D -->|yes| E
  E{{"Project, hidden or excluded folder inside?"}}
  E -->|yes| E1["it stays"]
  E -->|no| F
  F{{"Name taken there?"}}
  F -->|yes| F1["gets a (2)"]
  F -->|no| G
  G(["Moves with everything in it"])
```

| Folder | Files | Result |
|---|---|---|
| `Trip` | 40 photos, 1 text | **Photos & Videos/Trip** |
| `Flat` | 20 photos, 20 documents | stays, mixed |
| `Website` | software project | stays |

Code: [`move_folder`](../app/plans/whole.py), [`_stays`](../app/plans/whole.py)

## Johnny.Decimal folders

Best keyword wins, one point per word: “employment contract” 2, “contract” 1.

```mermaid
flowchart TD
  A(["A document"])
  A --> B
  B["Look for all keywords in its name"]
  B --> C
  C{{"Nothing found?"}}
  C -->|yes| C1["try the name of its folder"]
  C -->|no| D
  D{{"Still nothing?"}}
  D -->|yes| D1["the file stays"]
  D -->|no| E
  E(["Folder with the best score"])
```

| Document | Folder |
|---|---|
| `Passport scan.pdf` | **11.01 Identity documents** |
| `Tax return 2023.pdf` | **12.02 Taxes** |
| `Car insurance policy.pdf` | **13.01 Contracts** |
| `Rechnung Telekom.pdf` | **12.03 Invoices & receipts** |
| `Contratto di lavoro.pdf` | **22.02 Employment** |
| `Pasaporte.pdf` | **11.01 Identity documents** |
| `Apple pie recipe.pdf` | stays, no keyword |

Code: [`plan_jd_file`](../app/plans/johnny.py), [`keyword_weight`](../app/names.py)

## Applying a plan

Last check right before each move. Unsafe: skipped, with the reason.

```mermaid
flowchart TD
  A(["Next step of the plan"])
  A --> B
  B{{"File still there?"}}
  B -->|no| B1["skip"]
  B -->|yes| C
  C{{"New place free?"}}
  C -->|no| C1["skip"]
  C -->|yes| D
  D{{"Same size as in the scan?"}}
  D -->|no| D1["skip"]
  D -->|yes| E
  E{{"A duplicate: another unchanged copy there?"}}
  E -->|no| E1["skip"]
  E -->|yes| F
  F["Move the file"]
  F --> G
  G(["Write it down, next step"])
```

Code: [`_step`](../app/plans/journal.py), [`_why_not_quarantine`](../app/plans/journal.py)

## Undo

Steps in reverse. What can't go back stays, try again later.

```mermaid
flowchart TD
  A(["Last step first"])
  A --> B
  B{{"Changed by a newer plan?"}}
  B -->|yes| B1["undo that one first"]
  B -->|no| C
  C{{"File still there?"}}
  C -->|no| C1["stays in the list"]
  C -->|yes| D
  D{{"Old place free?"}}
  D -->|no| D1["never overwritten"]
  D -->|yes| E
  E["Move it back"]
  E --> F
  F["Remove folders the plan made"]
  F --> G
  G(["The step before"])
```

Code: [`_undo_move`](../app/plans/journal.py)
