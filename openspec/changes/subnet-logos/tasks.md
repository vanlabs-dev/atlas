# Tasks

## 1. Pi: read, fetch, check, store

- [x] 1.1 Codec `identity_logo_url` for the seventh field of `SubnetIdentitiesV3` (`livedata/atlas_live_codec.py`), with tests for a grown struct, an empty field and a short payload
- [x] 1.2 `sitedata/logos.py`: address checks, pinned fetch with a deadline, type and size checks, SVG checks, the sync plan and the sync, all with injected network calls
- [x] 1.3 `logos` command in `sitedata/atlas_sitedata.py`; a failed chain read or store write exits non-zero; a refused logo is a line of output
- [x] 1.4 `sitedata/tests/test_logos.py`: no test reaches the network
- [x] 1.5 Migration `sitedata/supabase/003_subnet_logos.sql`: public read, no public write
- [x] 1.6 `atlas-sitelogos.service` and `.timer` (daily, sandboxed, `OnFailure`), watched by the health watch at 30 hours, in the README schedule
- [x] 1.7 Dry run against mainnet from the workstation, no store write: 100 of 117 accepted

## 2. Site: serve and show

- [x] 2.1 `web/src/data/logos-core.ts` and `logos.ts`: the list, the address, the checks before a byte is served; "none" on any failed read
- [x] 2.2 Route `web/src/app/logos/[netuid]/[hash]/route.ts`; a header rule for it in `next.config.ts` (`web/src/lib/security-headers.ts`)
- [x] 2.3 `images.localPatterns` for `/logos/**` only, no remote pattern
- [x] 2.4 `SubnetLogo` on the screener (shortlists, change list, table), mining, fleet, network and home pages; tile and letter styles
- [x] 2.5 Unit tests (`web/tests/logos.test.ts`), served tests (headers, letter tiles), browser checks against the three logos of `scripts/mock-store.mjs`
- [x] 2.6 Checked by eye with the 103 fetched logos: 1,440px light and dark, 390px, mining, network
- [x] 2.7 `web/DESIGN.md`, `web/README.md`, `sitedata/README.md`, `docs/decisions.md`

## 3. Rollout (each step needs the operator's yes)

- [x] 3.1 Push; watch CI; `npm run check:browser -- https://www.subnt.dev` (letter tiles on every page; passes at `8aa7d1d`, 2026-12-10)
- [x] 3.2 Apply `003_subnet_logos.sql` to the hosted store; check that a write with the publishable key is refused (2026-12-10: `anon` and `authenticated` can select only; the live logo route went from 502 to 404)
- [x] 3.3 Deploy to the Pi (`python3 tools/atlas_deploy.py apply`); enable `atlas-sitelogos.timer`; start the service once and read its journal (2026-12-10: deployed at `e4ab61d`; first run stored 103, refused 14, exit 0)
- [x] 3.4 Within 15 minutes the live pages show logos; run the live browser check again (2026-12-10: 122 logos on `/screener`, logos on all five pages, 96 checks pass)
