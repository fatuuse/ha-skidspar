# Changelog

## 0.4.3 - 2026-12-29

### Fixed
- Requests already waiting their turn are no longer sent after another request hit a rate limit (at startup with several facilities, one HTTP 429 could still be followed by the other queued requests).
- An active window of 0–24 was treated as empty since 0.4.0, so the facility was fetched only at midnight. It is the whole day again.
- `report_trail_names` in the bus event now also names trails you do not follow (before, only followed trails got a name).
- The trail picker no longer has a hard-coded Swedish "(inaktivt)" in the labels; inactive trails are listed in the translated step description instead.
- The rating word rounds halves up (3.25 gives "Bra", like 3.75 gives "Riktigt bra"); before, Python's round-half-to-even gave "Ganska bra".

## 0.4.2 - 2026-12-28

### Changed
- README: badges (Home Assistant version, release, HACS, skidspar.se status, tests, installations) and an "Add to HACS" button. No changes to the integration itself.

## 0.4.1 - 2026-12-27

### Fixed
- Client tests: fake responses carry headers; new tests for retries, rate limits and the shared pause. No changes to the integration itself.

## 0.4.0 - 2026-12-25

### Added
- HTTP 429 (and 503 with `Retry-After`) pauses every request, for all facilities, as long as the site asks (15 min when it does not say). No repair issue, and scheduled ticks wait for the pause.
- Timeouts and server errors (5xx) are retried twice, after 5 and 15 s (not in the config flow).
- All requests are kept at least 3 s apart, shared by every facility and the config flow.
- The active window may run over midnight (end before start, e.g. 22–06).
- A warning under Repairs when the facility adds a trail you do not follow; saving the settings hides it.

### Changed
- A connection error or rate limit no longer falls back to the larger page variants (fewer requests, and no false "invalid page" repair).
- The settings use the loaded data, so they open while skidspar.se is down.
- The latest report: an undated report counts as newer when its id is higher than the newest dated one.
- Ruff targets Python 3.13.

## 0.3.1 - 2026-12-24

### Changed
- GitHub releases now take their notes from this changelog.

## 0.3.0 - 2026-12-24

### Changed
- Fewer devices: the followed trails no longer get a device each. Their entities sit on the facility device and carry the trail name.
- Per trail there are now two sensors: *last groomed* (with the trail facts as attributes) and *rating* (classic first, otherwise skate; both ratings and their words as attributes), plus the trail event.
- Removed sensors: separate classic and skate rating, and length (now attributes).
- Old trail devices and entities that no longer exist are removed automatically; entities that stay keep their entity id and history.

## 0.2.3 - 2026-12-23

### Changed
- Version bump only, no functional changes since 0.2.2.

## 0.2.2 - 2026-12-22

### Fixed
- `via_device_id` is only used when both the device registry and `DeviceInfo` support it; otherwise `via_device` is kept, so setup works on every supported Home Assistant version.

### Added
- Test that trail devices are linked to the facility device.

## 0.2.1 - 2026-12-20

### Changed
- Quiet spell now fetches at most every 12 hours (was 3): 06:00 and 18:00 with the default window.

### Fixed
- Trail devices use `via_device_id` on Home Assistant versions that support it (the old `via_device` warns and stops working in HA 2027.8); older versions keep `via_device`.
- No longer reads `DeviceInfo` fields back as dict keys (deprecated, DeviceInfo is a dataclass in newer Home Assistant; stops working in 2027.12).

## 0.2.0 - 2026-12-15

### Added
- `new_report` events now carry `automated`, `unverified`, the rating as text (`Helt okej`) and when the trail was last groomed according to the reporter (`Nyspårat`, `Igår`, …). Labels taken from the site's own report dialog.

### Fixed
- Ratings in reports per trail kept whole numbers only, so 2.5 became 2.

### Changed
- The debug log line for an event no longer includes the report text.

## 0.1.5 - 2026-12-13

### Fixed
- The quarter-hour schedule crashed on every tick (`dt_util.as_timezone` does not exist), so no scheduled updates ran.
- Debug log says `light=` instead of `facility_only=`.

### Added
- New reports now carry which trails they concern (`report_trail_ids`, `report_trail_names`) and, for a single trail, its ratings.
- `quality_scale.yaml` with a self-assessment against the Integration Quality Scale.
- Release workflow creates the tag, builds the zip and publishes the release; a second workflow deletes the tag when a release is deleted.

## 0.1.4 - 2026-12-13

### Added
- Home Assistant tests in `tests_ha/` (setup, schedule, coordinator, repairs, bus events, refresh button, config and options flow, diagnostics) and a `pytest-ha` CI job.

## 0.1.3 - 2026-12-13

### Changed
- Trail devices and the `trail_name` in the bus event include the length, e.g. `Konstsnöspår (2,5 km)`, so trails with similar names can be told apart. Entity IDs are unchanged.
- The update interval and the active hours in the options are sliders (1–18 h; 0–24 h).
- Default update interval is 6 hours (06:00, 12:00 and 18:00 within the active hours). Entries without saved options use the new default.

### Removed
- The options menu entry *Save raw pages for troubleshooting* (use the diagnostics download and debug logging instead). The options now open directly on the settings.

### Added
- The event entities have a `url` attribute with the link to the facility or trail page on skidspar.se.

## 0.1.2 - 2026-12-11

### Added
- Debug line `schedule started` when the quarter-hour check is registered, to make it visible that the schedule runs.

### Changed
- The config flow loads the facility through the light `.data` response first (about 77 kB instead of the 328 kB HTML page), with the same fallbacks as the coordinator.

## 0.1.1 - 2026-12-07

### Fixed
- Hassfest: the example link in the search step is now a description placeholder instead of text in the translations.
- CI: workflows for quality (ruff, mypy), tests, validate, tag and release; `pyproject.toml` has a `test` dependency group and `asyncio_mode = "auto"`.
- Mypy: event attributes can hold decimal ratings; removed the unused `rendered_at_ms`.

### Added
- README: notice that the integration is unofficial and may stop working.

## 0.1.0 - 2026-12-07

### Fixed
- More debug logging: skipped/started scheduled checks, which fetch variant was used, and detected events. The debug dump also saves the light `.data` response.
- A missing facility (HTTP 404 on `.data`) now raises the repair issue directly instead of trying the fallbacks.

### Added
- Bus event `skidspar_update` for every detected change, and `examples/alla-spar.yaml` that handles all trails and facilities with one trigger.
- Button *Refresh now* fetches the latest status outside the schedule (ignored within 30 s of a fetch).
- Quiet spell: with no grooming and no report for 48 hours the facility is fetched at most every 3 hours. Diagnostics show `quiet`.
- Off season: with no grooming and no report for 14 days the facility is fetched once a day; the normal interval resumes as soon as something happens. Diagnostics show `dormant`.
- Config flow: search on skidspar.se (via the `sok.data` response, the search page as fallback; at most 50 hits) or paste a facility link, then choose trails.
- Reads the facility data (React Router turbo-stream): the light `.data` response (facility route only, `?_routes=`) first, then the full `.data`, the page HTML as fallback. One request per update for all trails and reports.
- Sensors per trail: last groomed (classic and skate), classic and skate rating, length with trail properties.
- Sensors per facility: latest report, latest report date, notice, last fetched.
- Event entities: `groomed` and `status_changed` per trail; `new_report` per facility.
- Options: trail selection, update interval, active hours (default hourly, 06:00 to 22:00) and saving raw pages for troubleshooting.
- Diagnostics, repair issues for removed facilities and trails and unreadable pages, Swedish and English translations, icons.
- The site's facility-wide "hours since grooming" follows the latest report from anyone, so it is not used as a grooming time; grooming is only taken from per-trail values.
- Trail rating is the average star grade (0-5) with one decimal. Grooming time is read from `lastGroomed*` when it is a timestamp, otherwise from `ageHoursOf*Grooming` (the text, such as `1day`, is only a range and is ignored); such a time is only accurate to about an hour and is kept steady between refreshes.
- Tests for the stream decoder, parsing and change detection.
