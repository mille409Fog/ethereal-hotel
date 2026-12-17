# FIRMAMENT — sources and licence

`/firmament` draws one catalogue, and every star on its plate is a row of it. This file says where
those rows came from, under what terms, and what this repository did to them.

## The catalogue

**The HYG database, version 4.1**, by David Nash, published at
[astronexus.com](https://www.astronexus.com/hyg) and archived at
[github.com/astronexus/HYG-Database](https://github.com/astronexus/HYG-Database). HYG merges three
catalogues: Hipparcos, the Yale Bright Star Catalog (5th edition) and the Gliese Catalog of Nearby
Stars (3rd edition).

| Field   | Value                                                                    |
| ------- | ------------------------------------------------------------------------ |
| File    | `hyg/CURRENT/hygdata_v41.csv`                                            |
| Commit  | `3bf37f4b2d5460e1278286320d1d62fab9b493c1` (2024-08-17)                  |
| SHA-256 | `d9f69fd86bbf90a4e4d52b4c5c53eacfa6dfc0bfdef85bfd94f095e0bebe4ebd`       |
| Licence | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)          |

`scripts/build-firmament-catalogue.py` downloads exactly that file and refuses any other digest.

## The derived database is CC BY-SA 4.0 too

`backend/data/firmament.sqlite` is an adaptation of HYG, so **share-alike applies to it**: it is
licensed CC BY-SA 4.0, under the same terms as its source, and anyone may reuse it on those terms.
The file says so itself. Its `provenance` table carries the source, the version, the URL, the
SHA-256, the licence and this notice, so a copy that leaves the repository takes its terms with it.

The changes made in adapting it, as the licence asks:

- Only stars of apparent magnitude 6.5 or brighter are kept, and the Sun's row is dropped.
- HYG's 100,000 pc "no reliable parallax" sentinel is replaced by NULL. So are the absolute
  magnitude and the x/y/z HYG derived from that sentinel.
- Galactic longitude and latitude are added, computed from RA and Dec.
- A one-letter Morgan–Keenan spectral class is added, read from HYG's spectral type.
- The IAU names and genitives of the 88 constellations are added in a second table, keyed by HYG's
  three-letter code.

The SQLite file is the only thing in this repository under CC BY-SA. The code that builds it and
the route that draws it are not adaptations of HYG.

## On screen

The licence asks for attribution where the work is used. `/firmament` has no page yet. When it
does, it has to name HYG, David Nash and CC BY-SA 4.0 beneath the plate and link here. That is a
condition of drawing the plate, not a later polish.
