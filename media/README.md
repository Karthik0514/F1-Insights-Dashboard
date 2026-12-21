# Your photos and videos

Drop files in these folders and refresh the page. Nothing else to change.
Until a file exists, the app shows the driver's number or the track map instead.

| Put it here | Name it | Shown on | Best shape |
|---|---|---|---|
| `drivers/` | The driver, e.g. `norris.jpg`, `lewis-hamilton.png` or `max_verstappen.webp` | Driver cards, driver pages, podiums, tables, replays, home page | Portrait, face near the top, about 800 x 1000 |
| `circuits/` | The track id from the list below, e.g. `monza.jpg` | Race cards | Landscape, about 1000 x 700 |
| `scenes/` | `hero.mp4`, `hero.webm` or `hero.jpg` | Behind the home page headline | Landscape, about 1920 x 1080 |

- Drivers from every season since 2021 count. A small spelling mistake in a name is forgiven.
- Pictures: jpg, png, webp or avif. Keep them under about 300 KB each.
- Videos: mp4 (H.264) or webm, without sound, 5 to 15 seconds, under about 5 MB.
  They loop, and visitors can pause them.
- If the home page has no `hero` file, it uses the featured driver's photo. A cut-out
  with a transparent background (png or webp) looks best there.

Track ids: albert_park, americas, bahrain, baku, catalunya, hungaroring, imola,
interlagos, jeddah, losail, madring, marina_bay, miami, monaco, monza, red_bull_ring,
rodriguez, sepang, shanghai, silverstone, spa, suzuka, vegas, villeneuve, yas_marina,
zandvoort.

## Which pictures are allowed?

The app and its GitHub repository are public, so only use files you may republish.
Being on Google, Instagram or somebody else's GitHub does not make a picture free, and
official F1, team and TV footage is copyrighted. Good sources:

- **Wikimedia Commons** (commons.wikimedia.org): search for the driver. Most need credit.
- **Pexels** and **Pixabay**: free racing videos and photos.
- Photos and videos you took yourself.

Write the credits in a file named `credits.txt` in this folder, one line per picture,
for example: `norris.jpg: Jane Doe, CC BY-SA 4.0, Wikimedia Commons`. The app shows them
on its About page.
