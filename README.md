<h1><img src="./djang/static/img/icons/gamestore.png" width="35" height="35" align="absbottom" alt="GameStore"> GameStore</h1>

An online video game store and digital platform built with Django: catalog, cart, a library that tracks playtime, friends, gifts, reviews and news. Sign in with a password or with Google and Discord.

## What's inside

| Section | Features |
|---|---|
| 🛒 **Store** | "Game of the week" with a rotation timer and trailer, collections (6 games each, the rest in the catalog), a section bar "All games · Free · On sale · New", live search with match highlighting |
| 🔎 **Catalog** | Categories and collections, genre filter, sorting by price, discount, rating and title, search by title |
| 🎯 **Game page** | Full-screen screenshots and trailer, genres, developer, rating, star reviews with playtime and a "Helpful" button, time-limited discounts with a countdown |
| 📚 **Library** | Launching games and tracking playtime, "new" badges, favorites (drag and drop), wishlist, which friends play the game too |
| 🎁 **Gifts** | Gift a game to a friend right away or schedule it for a specific day and hour, cancel before delivery; the recipient sees a "You've received a gift" window |
| 👥 **Friends & profile** | Friend requests, custom nicknames for friends, blocking, comments on the profile wall, avatar and cover with cropping, profile and library visibility |
| 📰 **News** | Categories, monthly archive, search, likes |
| ⚙️ **Settings** | Accent color, font size and corner radius, blur toggle, Liquid Glass design, seasonal theme (Halloween), signed-in devices, linking Google and Discord, exporting your data to JSON |
| 🛡️ **Admin** | Games, DLC, collections, news and gifts, statistics: sales, popular games, new users per day. Import a game from Steam by link, drafts, discounts and collections for many games at once, screenshots in bulk |

Links to games and news unfurl nicely in Discord and Telegram: cover, title and description. The site adapts to phones.

## 📸 Screenshots

<!-- Images live in docs/screenshots/. To replace a screenshot, drop in a new file with the same name.
     To add one, put the file in that folder and add a cell to the table below (details in docs/screenshots/README.md). -->

| Store | Catalog |
|:---:|:---:|
| ![Store](docs/screenshots/home.jpg) | ![Catalog](docs/screenshots/catalog.jpg) |
| **Game page** | **Library** |
| ![Game page](docs/screenshots/game.jpg) | ![Library](docs/screenshots/library.jpg) |
| **Profile** | **News** |
| ![Profile](docs/screenshots/profile.jpg) | ![News](docs/screenshots/news.jpg) |

## Getting started

You'll need Python 3.12 and [uv](https://docs.astral.sh/uv/).

```
git clone https://github.com/rttemka31/gamestore.git
cd gamestore
uv sync
copy example.env .env
uv run manage.py migrate
uv run manage.py createsuperuser
uv run manage.py runserver
```

Fill in `.env` with your own values before starting (hints are in `example.env`). The site opens at http://127.0.0.1:8000/, the admin at http://127.0.0.1:8000/admin/.

## 💻 One-click launch (Windows)

Double-click **`start.bat`**: the server starts in a console window, and the site opens in your browser as soon as it's ready. To stop it, close the window or press Ctrl+C.

To launch from the desktop, create a shortcut to `start.bat` and give it the `tools/gamestore.ico` icon.

## 🌐 Public access through a tunnel

When the site is open to other people (for example, through Cloudflare Tunnel), set in `.env`:

```
DJANGO_DEBUG=0
DJANGO_HTTPS=1
```

And start the site with (`start.bat` does the same):

```
uv run manage.py serve
```

With `DJANGO_DEBUG=1` this is the usual `runserver`. With `DJANGO_DEBUG=0` it collects static files into `staticfiles/` and serves the site with [waitress](https://docs.pylonsproject.org/projects/waitress/), a multi-threaded production server that runs on Windows. Static files are served by WhiteNoise, compressed and with a content hash in the name (`style.3f9a1c….css`), so browsers and Cloudflare cache them for good and never show an outdated version. The tunnel's `X-Forwarded-Proto` header is trusted only from `127.0.0.1`.

To open the site on your phone, choose "На телефоне" in the user menu: it shows a link to copy. If the site is open at 127.0.0.1 on this computer, the link is taken from a running Cloudflare quick tunnel (cloudflared reports it on its local metrics port).

With `DJANGO_HTTPS=1` the site won't open at http://127.0.0.1:8000/, so for regular development switch back to `DJANGO_DEBUG=1` and `DJANGO_HTTPS=0`.

For password reset by email to work, fill in the SMTP settings in `.env` (`EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` and others, e.g. Gmail with an app password). Without them no emails are sent, and the site says so.

## Limitations (honestly)

- The interface is in Russian.
- There's no payment: a "purchase" puts the game straight into the library, a gift into the friend's library.
- "Launching" a game doesn't run it on your computer, it only counts playtime.
- Scheduled gifts and expired discounts are checked at most once a minute, when someone visits the site. So a gift may arrive about a minute later than scheduled.
- Django's built-in server can't serve video in chunks, so the trailer can't be seeked.
- The database is SQLite: enough for home and learning use, not for heavy load.

## Structure

Django 6.1 and django-allauth, SQLite database, frontend is Django templates with plain CSS and JS, no bundler and no npm.

```
config/                 Django settings, root URLs, WSGI/ASGI
mfs/                    the store app
    models.py           games, news, profiles, library, friends, reviews, gifts
    urls.py             all site URLs
    admin.py            admin panel
    steam_import.py     import a game from Steam by link (as a draft)
    middleware.py       expired discounts and scheduled gifts
    management/         commands: serve (start the site), backup_db (copy the database before a migration)
    security.py         rate limiting for sign-ins, sign-ups and password resets
    signals.py          profile creation, cleanup of old avatars and banners
    views/              views by site section
        common.py       shared helpers (cart, favorites, friend nicknames, safe redirects)
        store.py        home, catalog, game page, news, search, 404
        cart.py         cart, purchases and gifts
        library.py      library, starting and stopping games, favorites, wishlist
        accounts.py     sign-in, sign-up, password reset, own profile, settings, data export
        social.py       friends, blocking, other users' profiles, wall, reviews
        stats.py        admin statistics
    templatetags/       template filters (store_extras)
    tests/              tests, laid out the same way as views/
    migrations/         database migrations
djang/
    templates/          templates: base*.html, store/ — store, users/ — account, admin/
    static/
        css/            styles: style.css — shared, the rest — per page
        css/event/      seasonal themes (Halloween), css/design/ — Liquid Glass
        js/             scripts: js/pages/ — per page, js/event/ — for seasonal themes
        img/icons/      UI icons and logos
        fonts/          fonts
    media/              uploaded files (not in git)
tools/                  shortcut icon
start.bat               one-click launch
backups/                database copies made before migrations (not in git)
```

Tests: `uv run manage.py test mfs`.
