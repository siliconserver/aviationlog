# Changelog

All notable changes to AviationLog. Newest version on top.
This file is also shown on the "About" page; the top version is the app version.

## 0.8 (2026-12-17)
- About page: every version can be folded, only the newest (and versions newer than the installed one) are open. "Changes" opens the pull request of a version on GitHub, "Release" the release; the commits of a version can be unfolded. Issues named in the notes are links, and older versions got their issue links too (Issue #20)
- Update check: the About page shows the installed and the newest version from GitHub (asked at most every 6 hours); admins can "Check for updates". With the optional updater container (COMPOSE_PROFILES=updater, see README) an admin installs an update with one click; the desktop apps show a download link to the new installer instead (Issue #20)
- Release notes on GitHub link the pull request of the release
- Profile: set your first and last name; the menu shows the first name instead of the user name. The user name can be changed on the profile page (Issue #23)
- Profile picture: upload a picture on the profile page (JPEG, PNG, HEIC …); it is cropped to a square and shown in the menu before your name, otherwise the first letter. It is stored in the database and so part of every backup (Issue #23)
- Menu: a click on your name opens the profile, the role (ADMIN, VIEWER) is only shown in the tooltip, and a door icon replaces "Log out" (Issue #23)
- "Administration" is now called "Settings" and opens an overview with all areas; the CSV export moved there and is for admins only (Issue #23)

## 0.7.1 (2026-11-09)
- flightera: the airline comes as IATA code (e.g. "OU"). It is now looked up in the airline master data and sets operator name, IATA and ICAO code, instead of writing the code into the operator name. Unknown or ambiguous codes leave the operator unchanged

## 0.7 (2026-11-09)
- Aircraft data from airport-data.com (free, no key): "Info airport-data" on an aircraft page reads the aircraft's page there and fills in MSN, build year, delivery date, engines and Mode S code. If a registration was used by several aircraft, the newest one counts. Model, manufacturer and operator are only filled when empty. airport-data.com is only asked on this click, never automatically or for the whole collection
- Aircraft data from flightera.net: enter your free API key in Admin → Master data. "Info flightera" on an aircraft page fills in Mode S code, current airline and first flight; "Look up all aircraft of the collection" asks for every aircraft and shows the result for review like an import. Each aircraft found costs 1 credit (1000 a month for free), so flightera is never asked automatically; the lookup stops when the credits are used up and the remaining credits are shown next to the key
- The adsbdb button is now called "Info adsbdb"
- Import review: the delivery date is compared and applied as well

## 0.6.2 (2026-11-08)
- Import review: after "Save" on a row the page stays at that row instead of jumping back to the top; the saved row is outlined

## 0.6.1 (2026-11-08)
- The age of an aircraft is now counted from its build year instead of its delivery date. Without a build year the first flight is used, then the delivery date

## 0.6 (2026-11-08)
- Aircraft data from adsbdb.com (free, no key): "Load data" on an aircraft page looks up the registration and fills in type, manufacturer, Mode S code and operator. Fields you changed yourself (✎) stay; model and manufacturer are only filled when empty
- New aircraft from the sighting form, the fleet page and the photo scan are looked up automatically in the background (can be switched off in Admin → Master data)
- Admin → Master data: "Look up all aircraft of the collection" asks adsbdb for every spotted aircraft and every aircraft added by hand; the result is shown for review like an import

## 0.5 (2026-11-08)
- Airlines and airports can be edited (name, IATA and ICAO code, country and more; airports also type, city and coordinates). Changed fields are marked with ✎ and kept by every import, like for aircraft (Issue #15)
- New airlines and airports can be added by hand, e.g. ones missing from the master data or ones you want to spot. If it has an ICAO code, the next import merges it with the matching entry and keeps your values; sightings, spotting locations and aircraft move along (Issue #15)
- "Add aircraft" on a fleet page adds an aircraft that is not spotted yet; it counts towards the fleet as missing (Issue #15)
- Fleets: "Show all airlines" lists every airline in the database, not only those with a spotted aircraft
- Airlines and airports without sightings can be deleted; the aircraft of a deleted airline stay without airline, the spotting locations of a deleted airport are removed

## 0.4 (2026-11-08)
- Desktop apps open AviationLog in their own window instead of the browser (system web view: Edge WebView2 on Windows, WebKit on macOS and Linux); the menu has "Open in browser", "Open data folder" and the photo folder choice (Issue #11)
- Desktop apps: downloads (CSV export, backups, original photos) ask where to save the file; links to other websites open in the browser
- Desktop apps: the login page shows the start password until it is changed
- If the system has no web view, the desktop app falls back to the small control window and the browser

## 0.3 (2026-11-08)
- Desktop apps for Windows (installer), macOS on Apple silicon (DMG) and Debian/Ubuntu (.deb), attached to every release. They bring their own PostgreSQL database, open AviationLog in the browser and show a small window with the first login, the photo folder choice and a quit button; see "Desktop app" in the README (Issue #11)
- The registration search index (pg_trgm) is only created when the database offers it

## 0.2.4 (2026-11-08)
- Aircraft, fleets and airports lists can be sorted by clicking a column header: first click ascending, second click descending, third click back to the default order; a small arrow shows the direction
- The aircraft list sorts on the server, so the order applies across all pages and stays when you search or change the page; the "Sort" dropdown is replaced by the column headers

## 0.2.3 (2026-11-08)
- Photos: "Remove entry" button in the scan review; the folder on the NAS stays and comes back with the next scan
- Photos: the scan button is now called "Scan archive for new photos"; the buttons explain on mouseover what they do

## 0.2.2 (2026-11-07)
- Photo scan: invisible characters in folder names are ignored, e.g. a trailing space or dot that macOS stores on the NAS as a special character (shown as a box), zero-width characters, and decomposed umlauts
- Photo scan: folders without the type folder (`<Airline>/<REG Airline Type>/<date>`) are recognised, the type is taken from the aircraft folder; an airline abbreviation such as "MGA" for "Mavi Gök Airlines" is no longer taken as christening name

## 0.2.1 (2026-11-07)
- Fix: the photo scan failed completely ("surrogates not allowed") when a folder or file name on the NAS was not valid UTF-8, e.g. umlauts saved by an old program. Such names are now skipped and listed after the scan so you can rename them

## 0.2 (2026-11-07)
- "Registration unknown": aircraft whose registration you don't know can be added anyway, in the photo scan review (one checkbox per folder) and in "+ Sighting". They get a placeholder (?-1, ?-2 …), are not counted in fleet completion, and get their real registration later on the aircraft's edit page; if that registration already exists, the sightings and photos move there
- Photo scan: German military serials such as "15+11" are recognised as registrations
- Photo scan: a registration or military serial entered as a correction is accepted in any format (e.g. MM62243, 11-5101), so such folders can be applied

## 0.1.3 (2026-11-07)
- OpenSky notice: the aircraft database is unlicensed and provided "as is"; the notice and the paper OpenSky asks to cite are shown as an info box at "More about the source" (Master data) and at OpenSky Network (About), on hover, keyboard focus or tap
- Corrected the OpenSky license line: unlicensed, provided "as is"

## 0.1.2 (2026-11-07)
- Fix: map tiles from OpenStreetMap failed with 403 when the reverse proxy sets a strict Referrer-Policy; the map now always sends the origin as Referer

## 0.1.1 (2026-11-07)
- Fix: the OpenSky import failed with "ON CONFLICT DO UPDATE command cannot affect row a second time" when the file lists a registration more than once; such entries are now merged
- README: Traefik setup with the proxy network

## 0.1 (2026-11-07)
- First version: aircraft, sightings and photos with search across all fields
- Master data import from OpenSky, OurAirports and OpenFlights with review before applying; values edited by hand are protected
- Photos in two modes: upload (root server) or read-only scan of a NAS photo archive with review and corrections
- Previews for JPG, PNG, HEIF/HIF and Sony ARW, camera data (EXIF) per photo
- Fleet completion per airline ("X of Y") with inactive marking
- Spotting locations per airport and a map (OpenStreetMap)
- Dashboard with statistics, CSV export
- Users with admin and viewer roles, two-factor login with recovery codes, password reset by e-mail
- Daily database backups with restore, installable as an app on the phone, light and dark mode, English and German
