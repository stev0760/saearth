# 0010: Place search in the new-map wizard

Date: 2026-11-25. Status: accepted (owner, 2026-11-26).

## Decision

The new-map wizard finds places by name with the public Nominatim server of the
OpenStreetMap Foundation (https://nominatim.openstreetmap.org/search), in line with
decision 0008 ("a single lookup on button press"), until a bundled offline gazetteer
exists.

How it is used (`saearth.fetch.geocode`, engine function `search_places`):

- One request per press of the Search button. No search-as-you-type, no autocomplete
  (the policy forbids client-side autocomplete).
- At most one request per second from the engine: a process-wide lock on a monotonic
  clock.
- The client identifies itself as `saearth-engine`. No personal details, no e-mail,
  no user ids.
- Every answer is cached in the library (`<library>/cache/geocode/nominatim/`), keyed
  by the normalised search text and answer language; the same search never goes out
  twice.
- Typed coordinates ("41.137, -77.451") are answered locally, without the network.
- The user can switch online search off in Setup (`place_search_online` in the
  per-user settings); the policy asks that an app can be switched off without an
  update. With it off, the user types coordinates or clicks the map.
- The answer language follows the UI language (`accept-language`); the place's own
  name in its own script is kept as `local_name` (`namedetails`). Names are data,
  never instructions (rule 10).
- Results carry the attribution "Search © OpenStreetMap contributors, ODbL", shown
  under the results.

One replaceable network function (`http_get`); tests use answers made by hand
(Japanese, Ukrainian, Arabic names) and never touch the network unless
`SAEARTH_NETWORK_TESTS` is set.

## Terms it rests on

The Nominatim usage policy (https://operations.osmfoundation.org/policies/nominatim/,
no date on the page; read for `docs/research/data-sources-for-production.md` on
2026-11-24): an absolute maximum of 1 request per second; no client-side
autocomplete; a valid HTTP Referer or a User-Agent that identifies the application
(stock library User-Agents are blocked); results must be cached; attribution to
OpenStreetMap; apps should be switchable off without an update; bulk geocoding is
not allowed. The service may be withdrawn or throttled at any time.

## Open for the owner

- The policy and our research recommend a User-Agent with a contact URL
  (`AppName/version (+project URL)`). The task brief asked for the generic
  `saearth-engine`. Which one, once there is a public project URL? Settled by the
  owner on 2026-11-30: `SAndboxEarth/<version>`, no URL. The engine sends
  `SAndboxEarth/<version> (saearth engine)` (`saearth.fetch.USER_AGENT`), the app's
  window `SAndboxEarth/<version>`.
- A shipped app with many users should not depend on the volunteer-run server
  alone: decision 0008's bundled gazetteer (Overture divisions and places) is still
  to be built; Nominatim would then be the fallback.
- Whether to proxy and cache searches on our own host (the policy's "if at all
  possible, set up a proxy") once there is one.
