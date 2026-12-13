# Why the auto-blog workflow sometimes fails / is late, and the fix

## What was actually going wrong

1. **Real script crashes (fixed already, in earlier commits on this repo):**
   - When Gemini was overloaded (`503 UNAVAILABLE`) and the free backup writer kicked in, the
     code used to `raise RuntimeError` if the backup writer's H1 didn't contain the exact primary
     keyword, and one run even hit a `NameError: name 'primary_keyword' is not defined`. Both of
     those crashed the whole job. Current `generate_post.py` no longer raises for a mismatched H1 —
     it repairs the title instead — and the `NameError` path no longer exists. Since Dec 8, every
     `Auto Generate HTML Blog Post` run has succeeded.

2. **The real remaining problem: GitHub's own `schedule:` cron is unreliable.**
   GitHub documents that scheduled workflow runs on repos with little traffic can be delayed by
   hours or silently skipped, and that editing a cron expression can take up to 24h to actually
   take effect (you can see this in the Actions history: the "Daily Yarn Nest Health Check" run
   on 2026-12-13 fired at 06:09 UTC even though the committed cron says `0 16 * * *` / 16:00 UTC —
   that's GitHub using a stale cached schedule). The hourly trigger + `should_post.py` gate already
   in this repo is a reasonable mitigation, but it still depends on GitHub's scheduler firing *some*
   hourly run close to the target time, which it doesn't always do.

## The fix: trigger it from outside GitHub

`auto-blog.yml` now also listens for a `repository_dispatch` event (`run-auto-blog`). This lets a
dedicated, reliable external cron service call the GitHub API at exactly 10:00 and 18:00 Pakistan
time and start the job immediately — it does not wait in GitHub's own schedule queue at all. The
existing hourly `schedule:` trigger stays as a safety net underneath it.

### One-time setup (you do this, ~5 minutes)

1. **Create a GitHub token** (Settings → Developer settings → Personal access tokens → Fine-grained
   tokens → Generate new token):
   - Repository access: only `jamalsb/the-yarn-nes-a`.
   - Permissions: **Contents: Read and write**, **Actions: Read and write**.
   - Copy the token (starts with `github_pat_...`); you won't see it again.

2. **Create a free account at [cron-job.org](https://cron-job.org)** and add a new cronjob:
   - URL: `https://api.github.com/repos/jamalsb/the-yarn-nes-a/dispatches`
   - Request method: `POST`
   - Headers:
     - `Authorization: Bearer YOUR_GITHUB_TOKEN`
     - `Accept: application/vnd.github+json`
     - `Content-Type: application/json`
   - Body: `{"event_type":"run-auto-blog"}`
   - Schedule: twice a day, at **05:00 UTC** and **13:00 UTC** (= 10:00 and 18:00 Pakistan time).
     cron-job.org lets you pick a timezone directly — set it to `Asia/Karachi` and use 10:00 and
     18:00 there, so you don't have to convert.

3. Save it. From then on, cron-job.org pings GitHub at exactly those two times every day, and the
   post goes out immediately — no more waiting on GitHub's own scheduler.

### If you'd rather not create an external account

You don't have to: the hourly `schedule:` trigger that's already in the workflow keeps working as
before, it's just the part that's occasionally late by a few hours. The `repository_dispatch`
addition is additive and harmless either way — it does nothing unless something calls it.
