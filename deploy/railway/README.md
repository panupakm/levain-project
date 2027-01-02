# Levain on Railway

`.github/workflows/levain.yml` tests every pull request. After a merge to `main` it tests again, waits for
Panupak's approval, and then puts that exact commit on Railway.

## What happens

1. **Tests:** all of Levain's tests, including the browser tests. A skipped test fails the run.
2. **Online start:** the image Railway would run is built and started with a made-up book. A version that refuses
   the private address fails here. Pull requests stop after this step and never see the Railway token.
3. **Approval:** the run waits on the `production` environment. If that environment has no reviewer, the run stops.
4. **Deploy:** the commit is uploaded. An approval for a commit that is no longer the newest on `main` is refused.
5. **On Railway,** `start_online.py` copies the book and checks the copy, lets the new version open a throwaway
   copy, and only then starts Levain. It then checks that the first page opens and that no table has fewer rows.
6. **Verdict:** the run passes only if all of that succeeded for that commit.

GitHub never receives the book. Its log is public, so only fixed words are printed.

## Good to know

- Levain is unavailable while the version changes. If a check stops the new version, Levain stays down until
  someone goes back. Nothing goes back by itself.
- The copies are in `/data/deploy-backups`, on the same Railway volume as the book. They protect against a bad
  version, not against losing the volume. The separate daily copy covers that. They hold the book, not the photos,
  and are never deleted automatically.
- The data check counts rows. It does not notice a value that changed.
- Do not connect this repository to the Railway service: Railway would then also deploy on every push, without approval.
- Never add a public domain, a TCP proxy or `--manage-from-any-device`.

## Going back

**If the run says the book was not changed:** in Railway, open the `bakery` service, then Deployments. On the last
version that worked, choose the three dots, then Rollback.

**If the new version had started,** it may have upgraded the book, and older versions then refuse to open it.
Anything saved since the deploy is lost when the older book is put back. The replaced book is kept.

1. Set the variable `LEVAIN_HOLD` to `1` on the `bakery` service and deploy the change. Levain stays stopped.
2. Open a shell in the container with `railway ssh` and run `python put_back.py`. It lists the copies.
   Run it again with the name of the one to put back.
3. Use Rollback on the last version that worked. Rollback also restores that version's variables.
4. Check that `LEVAIN_HOLD` is gone, then open Levain and check the book.

## Testing these files

    python3 deploy/railway/run_tests.py
    python3 -m unittest discover -s deploy/railway
