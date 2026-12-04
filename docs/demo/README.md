# The demo recording

[`opspilot-demo.gif`](opspilot-demo.gif) (and [`opspilot-demo.mp4`](opspilot-demo.mp4)) is the
dashboard, recorded by Playwright from a script ([`web/e2e/demo.record.ts`](../../web/e2e/demo.record.ts)):

1. Sign in with a workspace API key.
2. Ask "Why is checkout returning 502s?". The agent's steps stream in as it takes them (recent
   deploys, the error rate, the runbooks), then the answer, with each statement linked to its source.
3. Open the incident: its answer, the proposed rollback and its risk, approve it, acknowledge
   the incident, and its timeline.
4. Open the investigation to see how the answer was reached: every model call and tool call,
   with what it returned.

**What it runs against.** The recording uses the same scripted API as the dashboard's browser
tests ([`web/e2e/mock-api.mjs`](../../web/e2e/mock-api.mjs)), so it's repeatable, offline and
free. The answer, steps and timings are fixtures, not a live model's. The dashboard itself is
the real build (`next start`).

**Recording it again:**

```bash
cd web && npm run build && cd ..
docs/demo/make.sh        # needs ffmpeg; writes the GIF and the MP4 here
```

**Recording against a real stack.** Start OpsPilot with a model key and the incident demo
([`demo/README.md`](../../demo/README.md)), run `bash demo/simulate.sh bad-deploy` so there's a
real incident, then start the dashboard against it and record:

```bash
cd web
OPSPILOT_API_URL=http://localhost:8000 npx next start --port 3100 --hostname 127.0.0.1 &
DEMO_API_KEY=ops_... DEMO_INCIDENT=<incident id> DEMO_QUESTION="Why is Kuturl failing?" \
  ../docs/demo/make.sh
```

A real investigation costs a little model quota and varies from run to run.
