# EkPhone

A weekly timetable that helps siblings share one phone when winter smog moves school online.

When smog moves Delhi classes online, siblings may all need the family's one phone at the same time. EkPhone uses family availability to suggest new lesson times for whole sections.

Built for AWS Winter Hacks 2026.

## Project documents

- [EkPhone — A school week on one shared phone.pdf](<EkPhone — A school week on one shared phone.pdf>): the pitch deck
- [EkPhone _ Product blueprint.pdf](<EkPhone _ Product blueprint.pdf>): the product blueprint

## Working together

1. Clone the repo: `git clone https://github.com/gurseeratkaur1/ekphone.git`
2. Make a branch for your work: `git checkout -b your-feature`
3. Commit, push, and open a pull request to `main`.

## Backend

[DESIGN.md](DESIGN.md) defines the contracts. The source tree originally contained that document and AGENTS.md. The two PNG diagrams it links to were absent. The implementation uses the written stages, tables and reference adapter.

| Area | Files |
| --- | --- |
| Calendar, clock, four API routes, authorization and run handoff | [domain.py](backend/domain.py), [api.py](backend/api.py) |
| DynamoDB keys, transactions, paginated reads, expiry, verification and publication | [store.py](backend/store.py) |
| Worker, canonical solver request, independent check and fairness history | [worker.py](backend/worker.py), [adapter.py](backend/adapter.py), [results.py](backend/results.py) |
| Authorized role views and 09:00 IST fallback | [views.py](backend/views.py) |
| School fixtures, calendar, accounts and setup | [fixtures.py](fixtures.py), [seed.py](seed.py) |
| Lambda image, ECR, IAM, Cognito, HTTP API and table | [Dockerfile](Dockerfile), [registry.yaml](infra/registry.yaml), [backend.yaml](infra/backend.yaml), [deploy.sh](deploy.sh) |

### External dependencies

Place the teammates’ unmodified files under `integrations/` before deployment. The release script checks for both packages before calling AWS.

- `scheduling_engine/` must provide `wire.input_digest`, `exchange.solve` and `exchange.check_and_prepare`. The import in [adapter.py](backend/adapter.py) assumes `exchange` exposes `SolveInput`. Confirm this import when the package arrives. The adapter uses the solver's Pydantic v1-contract models and delegates report binding to its check adapter. Keep the supplied `contracts_v1/` schemas in their original relative location.
- `checker.py` or `checker/__init__.py` must export `check(request, output)`. No stub is included. If the checker is unavailable or validation fails at runtime, an optimal candidate fails with `VALIDATION_FAILED` before staging.
- The image uses Python 3.12 on Linux x86-64, the Lambda image's AWS SDK, OR-Tools 9.15.6755, Pydantic 2.14.4 and tzdata. The design provides no tzdata version. Package availability and compatibility remain unverified.
- The documented solver accepts only four teachers, imposes a 360-minute span and caps the solve at 15 seconds with one worker. The full fixture has 20 teachers and is expected to fail with `INVALID_INPUT` until the solver changes. The backend preserves those settings. Full-scale timing remains unknown.
- The exact small school is absent. Supply its canonical SolveInput v1 JSON for the small importer. The acceptance counts in DESIGN.md depend on that roster and timetable.

### Prepare school data

Copy [full.example.json](infra/full.example.json) or [small.example.json](infra/small.example.json) into the ignored `local/` directory as `school.json`. The sample dates, usernames and non-routable host illustrate the configuration. Replace them for the deployment.

- List only permitted school dates in `schoolDates`. Omit holidays. Set `joinedOn` for the full roster. Optional `enrollment` maps individual child IDs to planned joining dates.
- The full generator fills 25 sections of 40 pupils and 703 households, including the eight same-section sibling pairs. It assigns five specialists per subject, one per grade, rotating the original slots across sections. IDs are `C0001`–`C1000`, `H1`–`H703`, `T<subject number><grade>` and `L<section>_<subject number>`. Subject numbers follow English, Hindi, Maths and Environmental Studies in that order.
- For the small school set `demoInput` to a project-relative JSON path. Only permanent fields from pupils, teachers and lessons are imported. Use `sectionLabels` to map any nonstandard section IDs to grade and letter strings such as `1A`. Choose school dates on or after the intended enrollment dates.
- Set `joinHost` to the approved lowercase hostname. By default the link is `https://<joinHost>/<lessonId>`. Optional `joinUrls` maps lesson IDs to exact HTTPS links on that host.
- Each account takes a Cognito `username`. Use one household for a parent, one teacher for a teacher, and neither for a coordinator. Add a teacher from the real demo roster to the small example. Each subject has one dataset and role. The setup script suppresses invitations and prompts for a permanent password for users in the initial password-change state. Keep passwords out of JSON.

### Mumbai deployment

The initial image contains the backend on the AWS Lambda Python 3.12 base image. Scheduling requires a full release with the external packages. The table and user pool were left empty.

| Setting | Value |
| --- | --- |
| API base URL | `https://xsc8nzsp70.execute-api.ap-south-1.amazonaws.com` |
| Cognito domain | `https://ekphone-in-7c12f91b.auth.ap-south-1.amazoncognito.com` |
| Pool / public client | `ap-south-1_93WncscRH` / `3k7vk4421rbnm42n2ugbrukl2b` |
| Callback | `http://localhost:3000/callback` |
| Scopes | `openid ekphone/access` |
| DynamoDB table | `ekphone-School-UK51ZAF3CE1F` |

### Deploy a full release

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

Seeding is separate and optional. Leave this command out to keep DynamoDB empty.

```sh
python3 seed.py local/school.json --stack "$STACK_NAME" --apply
```

The first command that provisions infrastructure is the registry stack deployment in `deploy.sh`, after the Docker build. The script pushes a unique immutable tag, resolves its digest and deploys both Lambda handlers from that digest. The stack outputs include the API URL, Cognito sign-in domain, pool, client, scope and table. The table and repository have retention policies.

Seeding validates the fixture and original timetable, writes missing config records, reads them back, then adds missing dates and account mappings. Rerun the same configuration after an interruption. Existing day locks and runs are preserved. Use a new dataset ID for a changed roster, policy or links. Run setup separately for each dataset.

Use Cognito authorization code flow with PKCE and scopes `openid ekphone/access`. Send the access token as a Bearer token. The gateway checks JWTs before Lambda. For uncertain writes, refresh with `GET /v1/days/{date}` before deciding whether to repeat. POST has no body and returns 202 after handoff.

Keep the shared demo offset fixed during runs. Only use a signed nonzero value in a demo. Token checks and elapsed budgets use real time. Worker logs contain status, timings, item sizes and counts for later measurement.
