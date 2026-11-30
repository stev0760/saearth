# 78: "certificate has expired" on a tester's computer (0.7.7)

Date: 2026-11-30. Fixed in 0.7.8.

## What was reported

A tester ran the 0.7.7 release on another Windows computer and made a new map. In the
download step, 13 sources failed, each with the same detail:

    network unavailable: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed:
    certificate has expired (_ssl.c:1010)

The app called it "The computer could not reach the data service" and said to check the
internet connection; the connection was fine. One source arrived: land cover, from ESA
WorldCover on Amazon's servers.

## What was run (on the developer's computer)

The certificate chains the data servers sent on 2026-11-30 (`openssl s_client`):

| Server | Used for | Chain |
|---|---|---|
| overpass-api.de | Overpass (details, shops, car parks, ...) | Let's Encrypt YE1, Root YE, cross-signed by ISRG Root X2, cross-signed by ISRG Root X1 |
| stac.overturemaps.org | the Overture file catalogue, read before roads, water, land use, buildings, places | Let's Encrypt YE2, Root YE, X2, X1 |
| nominatim.openstreetmap.org | place search | Let's Encrypt YR1, Root YR, cross-signed by X1 |
| overpass.kumi.systems | the second Overpass server | YR1, Root YR, X1 |
| esa-worldcover and overturemaps buckets on Amazon S3 | land cover, Overture files | Amazon RSA 2048, Amazon Root CA 1, Starfield |

Every source that failed reaches a Let's Encrypt server first; the one that worked does
not. None of these chains holds an expired certificate.

Python's check was then run against those servers with chosen sets of trusted roots
(the engine's own `urllib` path, OpenSSL 3.0 of the engine's Python 3.12):

| Trusted roots | Let's Encrypt servers | Amazon |
|---|---|---|
| Mozilla's list without any ISRG root | "unable to get local issuer certificate" | ok |
| the same plus the expired DST Root CA X3 and the expired cross-sign of ISRG Root X1 (2024-09-30) | **"certificate has expired"**, the tester's message | ok |
| the same plus Mozilla's full list (`certifi`), as 0.7.8 does | ok | ok |
| Windows' own check (`truststore`, this computer) | ok | ok |

This computer's Windows store holds the current ISRG Root X1 (to 2035), so 0.7.7 works
here.

## Cause (inferred, not seen on the tester's computer)

Python on Windows trusts only the roots already stored on the computer
(`ssl.create_default_context` reads the Windows "ROOT" and "CA" stores) and never asks
Windows to download a missing root, which Windows does only for its own certificate
checks. Chrome, Firefox and current Edge carry their own root lists, so browsing does
not fill the Windows store either. A store that kept the old, expired Let's Encrypt
roots from before 2021 and never received the current ISRG roots gives exactly the
tester's message on every Let's Encrypt server and none on Amazon's. Let's Encrypt's
2026 chains (Root YE and YR) need ISRG Root X1 or X2 at the top.

## Fix (0.7.8)

- `saearth.fetch.tls_context()`: the computer's own roots first (so a company's or a
  security program's root still counts), then the Mozilla root list that ships with
  the engine (`certifi`, already in the package for rasterio and pyproj, now a direct
  dependency). OpenSSL prefers the current root over an expired one of the same name.
  All six places that open a connection pass it; a test fails if one does not.
- A certificate failure has its own message: the secure connection was refused; check
  the computer's date and time; security software that scans web traffic can also
  cause it; use the newest version. Place search no longer calls it "offline".
- Not chosen: `truststore` alone (Windows' own check). It would download missing roots
  through Windows Update, but not where that is switched off or blocked, which may be
  why the tester's computer never got the current root.

## Tested

- `engine/tests/test_tls.py`: the new check trusts ISRG Root X1 and X2 with no roots
  from the computer, keeps the computer's roots, and every `urlopen` passes it. With
  `SAEARTH_NETWORK_TESTS` set, the 0.7.7 failure is reproduced against
  stac.overturemaps.org and nominatim.openstreetmap.org (Python's own check: "certificate
  has expired") and the engine's check connects.
- The packaged 0.7.8 engine (frozen) made a real place search with a fresh library.

Not tested: 0.7.8 on the tester's computer.
