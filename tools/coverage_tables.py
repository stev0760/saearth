"""Write the biome and locale coverage tracker into docs/research/biomes-and-locales.md.

The summary and the two tables of the tracker are written from data/locales/coverage.txt
(saearth.model.coverage), after the rows are checked against the tables a build reads.

    python tools/dev.py py tools/coverage_tables.py          write the document
    python tools/dev.py py tools/coverage_tables.py --check  only say whether it is current
"""

from __future__ import annotations

import sys

from saearth.generate.biome import load_biomes
from saearth.generate.locales import load_locales
from saearth.model import coverage as cv


def main() -> int:
    cov = cv.load_coverage()
    countries = cv.load_countries()
    locales = load_locales()
    biomes = load_biomes()
    found = cv.problems(cov, countries, locales, biomes)
    if found:
        print("The tracker data does not hold:")
        for problem in found:
            print(f"  {problem}")
        return 1
    text = cv.DOC_FILE.read_text(encoding="utf-8")
    new = cv.update_doc(text, cv.blocks(cov, countries, locales, biomes))
    if "--check" in sys.argv[1:]:
        if new != text:
            print(f"{cv.DOC_FILE.name} is out of date: run tools/coverage_tables.py")
            return 1
        print(f"{cv.DOC_FILE.name} is current")
        return 0
    cv.DOC_FILE.write_bytes(new.encode("utf-8"))
    print(f"wrote the tracker into {cv.DOC_FILE.name}")
    print(cv.summary(cov, countries, locales, biomes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
