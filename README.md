# News Image 20261206 — Sunday 6 December 2026 in one image

A pure-stdlib Python 3.13 program that renders a 1024×1024 newspaper front page
summing up the world news of Sunday 6 December 2026: 33 stories across 10 regions,
with 3 equal lead cards, 10 small cards, a numbered world map, a numbers bar, a
UTC timeline, a 20-item "ALSO ON SUNDAY" list, a DATE CHECK box and a HOW SURE
badge legend. All scenes are drawn vector illustrations, not photographs.

## Run

```sh
python3 main.py
```

Writes `entry.png` to `$MAKEFUN_OUTPUT_DIR` (or `/output` if unset). Two runs
produce byte-identical output. Fonts are bundled under `fonts/` (DejaVu, see
`fonts/LICENSE-DejaVu.txt`); the program loads them relative to `main.py` and
needs no network access.

## License

The entry program is released under the MIT license (see `LICENSE`). The DejaVu
fonts are covered by their own license in `fonts/LICENSE-DejaVu.txt`.
