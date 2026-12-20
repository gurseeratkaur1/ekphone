# EkPhone

A daily timetable that helps siblings share one phone when winter smog moves school online. Built for AWS Winter Hacks 2026.

[DESIGN.md](DESIGN.md) is the full design: data, API, solver objectives, checks and publication.

## Layout

| Path | What it is |
| --- | --- |
| [backend/](backend/) | Lambda handlers: four API routes, run worker, DynamoDB store, solver adapter, role views |
| [scheduling_engine/](scheduling_engine/) | OR-Tools CP-SAT solver, called in process by the worker (`exchange.solve`) |
| [scheduling_engine/checker.py](scheduling_engine/checker.py) | Independent recount of every solver result before publication |
| [infra/](infra/), [Dockerfile](Dockerfile), [deploy.sh](deploy.sh) | ECR, Lambda, Cognito, HTTP API and DynamoDB; build and release |
| [fixtures.py](fixtures.py), [seed.py](seed.py) | 750-pupil school generator and data/account setup |
| [frontend/](frontend/) | React web app for parents, teachers and the coordinator |

## Three-family walkthrough

Open [the example](https://xsc8nzsp70.execute-api.ap-south-1.amazonaws.com/?example) or use **See an example family** on the homepage. Every calendar day is selectable. This isolated replay uses synthetic data and requires no sign-in. Dates label the selected day and the two preceding school days. No change writes to DynamoDB or locks a real schedule.

1. Start with all phones free. Three siblings have 12 different classes concentrated in four slots. They can join four. The twins share four streams in 3B for eight offers, and Riya has four. That makes 16 of 24. Moving six classes gives the siblings ten slots, raising the total to 22. The two remaining misses are unavoidable.
2. Switch off history, then restore it. The same 22 lessons are possible either way. Compare the three-day missed subjects table. With history, each sibling misses two lessons over three days.
3. Select work calls and the Maths teacher’s absence. The siblings need nine classes and have eight free slots. Their offers rise from four to eight. The twins and Riya have nine offers between them. The total goes from 13 of 18 to 17 of 18. The six cancelled child-lessons are excluded.
4. Try the market and delivery constraints separately. Compare which whole-section classes moved and which families benefited. Offers measure possible access, not recorded attendance.

### Rebuild and test

The worker sends the compact backend request format; the engine also accepts the extended v1 format used by its examples. Every candidate must pass `check_and_prepare` before staging.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r scheduling_engine/requirements-dev.txt boto3
.venv/bin/python -m pytest -q scheduling_engine/tests tests
.venv/bin/python showcase.py
npm --prefix frontend run build
```

`tests/test_storage.py` runs the real `Store`, API and demo code against scripted DynamoDB replies (botocore `Stubber`), covering pagination, unprocessed batch writes, conditional transactions, duplicate worker claims and expiry races. It needs no AWS account.

`showcase.py` uses the six-child example school, backend adapter, solver, checker and publication mapping. It solves two prior days and the 32 combinations of three phone constraints, one absence and the history switch. It saves only the public example data to `frontend/src/showcase.json`. Equal-score assignments can vary on regeneration. Regenerate when changing the model or example. The browser loads the checked plans on demand. Normal signed-in plans still run on the worker.

## Prepare school data

Copy [full.example.json](infra/full.example.json) into the ignored `local/` directory as `school.json`. The sample dates, usernames and non-routable host illustrate the configuration. Replace them for the deployment.

- List only permitted school dates in `schoolDates`. Omit holidays. Set `joinedOn` for the full roster. Optional `enrollment` maps individual child IDs to planned joining dates.
- For a new roster, `teacherNames` maps teacher IDs to display names. Only the coordinator receives this list. The web app shows fictional names for generated parent usernames (`parent-h1` through `parent-h453`), student labels and teacher placeholders, independently of the clock. Existing profile and roster names take precedence.
- The full generator fills 25 sections of 30 pupils (`CLASS_SIZE` in `fixtures.py`) and 453 households, including the eight same-section sibling pairs. It assigns five specialists per subject, one per grade, rotating the original slots across sections. IDs are `C0001`–`C0750`, `H1`–`H453`, `T<subject number><grade>` and `L<section>_<subject number>`. Subject numbers follow English, Hindi, Maths and Environmental Studies in that order.
- Set `joinHost` to the approved lowercase hostname. By default the link is `https://<joinHost>/<lessonId>`. Optional `joinUrls` maps lesson IDs to exact HTTPS links on that host. Join opens a classroom preview for the homepage sample and placeholder hosts such as `meet.example.com`. Use real meeting URLs for video calls.
- Each account takes a Cognito `username`. Use one household for a parent, one teacher for a teacher, and neither for a coordinator. Each subject has one dataset and role. The setup script suppresses invitations and prompts for a permanent password for users in the initial password-change state. Keep passwords out of JSON.

## Mumbai deployment

| Setting | Value |
| --- | --- |
| Public app and API | [Open EkPhone](https://xsc8nzsp70.execute-api.ap-south-1.amazonaws.com/) |
| Cognito domain | `https://ekphone-in-7c12f91b.auth.ap-south-1.amazoncognito.com` |
| Pool / public client | `ap-south-1_93WncscRH` / `3k7vk4421rbnm42n2ugbrukl2b` |
| Callbacks | `https://xsc8nzsp70.execute-api.ap-south-1.amazonaws.com/callback` and `http://localhost:3000/callback` |
| Scopes | `openid ekphone/access` |
| DynamoDB table | `ekphone-School-UK51ZAF3CE1F` |

## Deploy a full release

For a full release, use Docker with Linux amd64 build support, AWS CLI and Python 3.12 with boto3 and time zone data. Authenticate through AWS CLI in the intended account. Set `CALLBACK_URL` to an HTTPS OAuth callback or a localhost development URL. Reuse the existing stack and domain when updating the Mumbai deployment.

```sh
export AWS_PROFILE=ekphone
export AWS_REGION=ap-south-1
export AWS_DEFAULT_REGION="$AWS_REGION"
export CALLBACK_URL=http://localhost:3000/callback
export DOMAIN_PREFIX=ekphone-in-7c12f91b
export WORKER_MEMORY_MB=3008
export STACK_NAME=ekphone
export DEMO_OFFSET_SECONDS=0
./deploy.sh --apply
```

The Mumbai account currently limits Lambda memory to 3,008 MB. Restore the design value `WORKER_MEMORY_MB=10240` once the account supports it.

The Mumbai demo uses `DEMO_OFFSET_SECONDS=127285`. Keep that value for demo updates. The zero setting above restores real time. The stack's `WebUrl` is the public site. A separate Lambda serves the built website from private S3 storage on the same gateway as the authenticated school API. Keep the existing `ExistingWebBucket` parameter on updates. New stacks create their own bucket by default.

The full release also applies the EkPhone sign-in theme. To update only the hosted sign-in page of an existing stack, set `AWS_PROFILE`, `AWS_REGION` and `STACK_NAME` as above and run `./deploy.sh --apply-sign-in`. This uploads `infra/sign-in.css` and `infra/sign-in.png` to the stack's Cognito app client. The deployer needs `cognito-idp:SetUICustomization`.

### Frontend-only release

Without Docker, or when only `frontend/` changed, rebuild the web app with the stack's sign-in settings and upload it. Keep the demo offset the stack uses (`127285` for the Mumbai demo).

```sh
out() { aws cloudformation describe-stacks --stack-name "$STACK_NAME" --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue | [0]" --output text; }
bucket=$(out WebBucket)
VITE_COGNITO_DOMAIN=$(out SignInDomain) VITE_COGNITO_CLIENT_ID=$(out ClientId) \
  VITE_DEMO_OFFSET_SECONDS=127285 npm --prefix frontend run build
aws s3 sync frontend/dist/ "s3://$bucket/" --exclude index.html
for page in index.html callback; do
  aws s3 cp frontend/dist/index.html "s3://$bucket/$page" --content-type text/html --cache-control no-cache
done
```

This changes neither the backend image nor the stack. Backend changes still need the full release.

Seeding is separate and optional. Leave this command out to keep DynamoDB empty.

```sh
python3 seed.py local/school.json --stack "$STACK_NAME" --apply
```

The first command that provisions infrastructure is the registry stack deployment in `deploy.sh`, after the Docker build. The script pushes a unique immutable tag, resolves its digest and deploys both Lambda handlers from that digest. The stack outputs include the API URL, Cognito sign-in domain, pool, client, scope and table. The table and repository have retention policies.

For a demo, `demo.py` gives every household that has not answered random busy times for one date:

```sh
python3 demo.py <datasetId> <date> --stack "$STACK_NAME"
```

Each write is a transaction that requires the day to be unlocked and the household's answer to be absent. A family that answers during the fill keeps its answer, and the fill stops if planning starts. Writes are paced and retried on contention or throttling. Run it before real families use that date.

Seeding validates the fixture and original timetable, writes missing config records, reads them back, then adds missing dates and account mappings. Rerun the same configuration after an interruption. Existing day locks and runs are preserved. Use a new dataset ID for a changed roster, policy or links. Run setup separately for each dataset.

Use Cognito authorization code flow with PKCE and scopes `openid ekphone/access`. Send the access token as a Bearer token. The gateway checks JWTs before Lambda. For uncertain writes, refresh with `GET /v1/days/{date}` before deciding whether to repeat. POST has no body and returns 202 after handoff.

Keep the shared demo offset fixed during runs. Only use a signed nonzero value in a demo. Token checks and elapsed budgets use real time. Worker logs contain status, timings, item sizes and counts for later measurement.

## Run the web app

```sh
cd frontend
cp .env.example .env.local   # API URL, Cognito domain and client ID from the stack outputs
npm install
npm run dev                  # http://localhost:3000
```

- Port 3000 and `/callback` must match the stack's `CallbackUrl` (`http://localhost:3000/callback`).
- Sign-in uses the Cognito Hosted UI (authorization code + PKCE). The role comes from the account created by `seed.py`.
- The API sends no CORS headers, so the browser calls `/v1/...` on port 3000 and Vite forwards it to `VITE_API_BASE`.
- Time windows (IST): parents mark busy times from 18:00 the day before until 08:00; teachers confirm attendance 00:00–08:00; the coordinator can make the plan at any time, which closes input for that date. From 09:00 the original timetable applies until a plan is published, including while a late plan is still being made.
