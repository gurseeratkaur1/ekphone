# EkPhone

**One phone, a fair turn for every child.** Built for AWS Winter Hacks 2026.

[Watch the demo](https://youtu.be/9QFIvQKMce8) · [Try the example family without signing in](https://xsc8nzsp70.execute-api.ap-south-1.amazonaws.com/?example) · [Open the live app](https://xsc8nzsp70.execute-api.ap-south-1.amazonaws.com/) · [Run locally](#rebuild-and-test)

When winter smog moved Delhi schools online, [families described siblings missing lessons because they shared one phone](https://www.ndtv.com/india-news/delhi-pollution-shared-phones-missed-lessons-students-face-challenges-as-delhi-schools-go-online-7072606). If three classes start at nine, a parent has to choose who gets to join.

EkPhone changes the school timetable. It moves whole classes, keeping each teacher and their pupils together. In our synthetic example, six moves let three siblings join **10 of 12 lessons, up from 4**, on the same phone.

## Who gets the extra turns?

The siblings have ten available periods for twelve lessons. EkPhone uses earlier clashes to decide who gets the next turn. The last three columns show how many lessons each child misses over three days.

| Plan in the [saved example](frontend/src/showcase.json) | Lessons accessible today | Ananya | Kabir | Meera |
| --- | ---: | ---: | ---: | ---: |
| Original timetable | 4 of 12 | — | — | — |
| Rescheduled without history | 10 of 12 | 1 | 2 | 3 |
| Rescheduled with history | 10 of 12 | 2 | 2 | 2 |

Both comparisons use the same two days of [synthetic history](scheduling_engine/fixtures/subject_history.json). Only the last plan considers those earlier clashes when scheduling today. Meera gets one more lesson without reducing the family’s total. These figures measure which lessons the children could join. EkPhone does not track attendance.

## For judges

The [five-scene walkthrough](#example-family-walkthrough) runs without an account. To test a live solve, use the passwords in the private submission notes.

| Role | Username | What to try |
| --- | --- | --- |
| Parent | `parent-h1`, `parent-h247`, `parent-h300` | Pick a date and mark when the phone is busy, for example a work call. See each child's timetable once the plan is published. |
| Teacher | `teacher-t11` | Pick a date and mark yourself present or absent. Absent lessons are cancelled in the plan. |
| Coordinator | `coordinator` | Pick a date, start the plan and watch it finish. It is solved on AWS Lambda, checked independently, then published to parents and teachers. |

Use the same unpublished date for all three roles. Save the parent and teacher answers first, start the plan as coordinator, then sign back in as the parent to see the result. A published plan is final for that date. If planning fails, answers reopen for corrections before the coordinator retries.

## How AWS publishes a timetable

[![EkPhone scheduling on AWS. Cognito authenticates users, API Gateway routes requests to Lambda, and an asynchronous worker checks schedules before publishing to DynamoDB.](docs/aws-architecture.png)](https://excalidraw.com/#json=eUExA0XGueuwiTWPNFtnN,S-69KF40TissC44PMj5aaQ)

Click the diagram to open the original Excalidraw board. Its timing, fallback and retry notes describe an earlier design. The current app accepts answers until planning starts, reopens them after failure and only displays published schedules.

- **Freeze the answers.** A DynamoDB transaction starts one run for the date and locks responses. A simultaneous save either makes it into the plan or gets rejected.
- **Solve and check.** The API returns immediately after handing off the run. A Lambda worker runs OR-Tools CP-SAT and an independent Python checker. They enforce phone availability, teacher and class conflicts, lunch, and a maximum of two consecutive teaching periods. An absent teacher’s lessons are cancelled.
- **Publish together.** The worker saves each household’s results before marking the run published. Families see the plan only after that final update. Future runs can use clashes from up to four earlier published dates.

See [DESIGN.md](DESIGN.md) for the scoring rules, API and failure handling, and [the CloudFormation template](infra/backend.yaml) for the deployed services.

## Scope and limits

- The public example replays checked plans. Signed-in scheduling uses a synthetic school with 750 pupils, 25 sections and 453 household phones. The [benchmark](scheduling_engine/README.md#benchmark-the-solver) tests scheduling at that size. It does not simulate 750 simultaneous users.
- The app has no roster upload page. To load a school into your own AWS stack, [prepare a configuration](#prepare-school-data) and [run the seeder](#seed-a-school-and-prepare-a-demo).

## Layout

| Path | What it is |
| --- | --- |
| [backend/](backend/) | Lambda handlers: four API routes, run worker, DynamoDB store, solver adapter, role views |
| [scheduling_engine/](scheduling_engine/) | OR-Tools CP-SAT solver, called in process by the worker (`exchange.solve`) |
| [scheduling_engine/checker.py](scheduling_engine/checker.py) | Independent recount of every solver result before publication |
| [infra/](infra/), [Dockerfile](Dockerfile), [deploy.sh](deploy.sh) | ECR, Lambda, Cognito, HTTP API and DynamoDB; build and release |
| [fixtures.py](fixtures.py), [seed.py](seed.py) | 750-pupil school generator and data/account setup |
| [frontend/](frontend/) | React web app for parents, teachers and the coordinator |

## Example family walkthrough

Open [the example](https://xsc8nzsp70.execute-api.ap-south-1.amazonaws.com/?example) or use **See an example family** on the homepage. It is a five-scene walkthrough of one synthetic family: three siblings sharing one phone, moved lessons, earlier missed turns, work calls and an absent teacher. Every plan it shows was solved and checked in advance. It requires no sign-in and writes nothing to DynamoDB. Use the arrow keys to change scenes, H to hide the controls for recording and R to reset. Add `&intro` to the URL to play the logo opening.

1. **One phone** shows three siblings with 12 lessons in four periods. They can join four.
2. **Make room** switches between the original timetable and a plan that moves six classes. The siblings can join ten lessons. Each offer means a child can join, regardless of actual attendance.
3. **Remember yesterday** compares plans with and without two days of earlier clashes. Both offer ten lessons today. With history, each sibling misses two lessons across the three days.
4. **The phone is away** reserves 10:30 and 14:45 for work calls. The siblings can join eight lessons.
5. **A teacher is absent** cancels Maths. The siblings can join all nine remaining lessons. Across the six pupils in the example school, all 18 remaining lessons are accessible.

Each scene starts with its own settings. Work calls and absence are separate examples.

## Rebuild and test

Run these commands from the repository root on macOS or Linux with Python 3.12, Node.js 22.12 or newer and npm. The local tests and public example need no AWS account. To use sign-in, [configure the web app](#run-the-web-app) before building.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r scheduling_engine/requirements-dev.txt boto3
.venv/bin/python -m pytest -q scheduling_engine/tests tests
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run build
```

`tests/test_storage.py` runs the real `Store`, API and demo code against scripted DynamoDB replies (botocore `Stubber`), covering pagination, unprocessed batch writes, conditional transactions, duplicate worker claims and expiry races. It needs no AWS account.

The frontend tests cover stalled requests, cancellation and confirmation of interrupted writes. To rebuild the example in memory, compare it byte for byte with the saved JSON and verify the three-day totals above, run `.venv/bin/python -m pytest -q tests/test_integration.py::test_walkthrough`.

After changing the model or example, run `.venv/bin/python showcase.py` before testing and building. It rewrites `frontend/src/showcase.json` with four checked plans. The generator uses one CP-SAT worker, seed 1 and the two most recent entries from the synthetic history fixture, dated to the two days before the example. Use the pinned solver version for reproducible ties. Live AWS runs use six solver threads and may choose different equal-score plans.

The [750-pupil benchmark](scheduling_engine/README.md#benchmark-the-solver) runs locally with reproducible phone availability. The AWS worker normally allows 60 seconds for solving, or 15 seconds with no history, busy slots or absences. The solver sets aside 5% of its budget, up to three seconds, for shutdown and recounting. For schools with at least 40 lessons it checks a complete assignment before optional calendar optimization. A complete feasible plan still needs independent validation before publication.

## Prepare school data

Copy [full.example.json](infra/full.example.json) into the ignored `local/` directory as `school.json`. Create `local/` if needed. Set the dates and usernames for this deployment and fill in the empty `joinHost`. Use `meet.example.com` for a preview with no video call.

- `schoolDates` lists dates to create up front. Other dates can be viewed without creating records. The first valid save or plan start creates the day. Set `joinedOn` for the full roster. Optional `enrollment` maps individual child IDs to planned joining dates.
- For a new roster, `teacherNames` maps teacher IDs to display names. Only the coordinator receives this list. The web app shows fictional names for generated parent usernames (`parent-h1` through `parent-h453`), student labels and teacher placeholders, independently of the clock. Existing profile and roster names take precedence.
- The full generator fills 25 sections of 30 pupils (`CLASS_SIZE` in `fixtures.py`) and 453 households, including the eight same-section sibling pairs. It assigns five specialists per subject, one per grade, rotating the original slots across sections. IDs are `C0001`–`C0750`, `H1`–`H453`, `T<subject number><grade>` and `L<section>_<subject number>`. Subject numbers follow English, Hindi, Maths and Environmental Studies in that order.
- Set `joinHost` to the approved lowercase hostname. By default the link is `https://<joinHost>/<lessonId>`. Optional `joinUrls` maps lesson IDs to exact HTTPS links on that host. Only lessons sharing one teacher or one section may reuse a URL. The signed-in app opens a classroom preview for placeholder hosts. The homepage timetable is a static illustration.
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

Complete [local setup](#rebuild-and-test) first. Install Docker with Linux amd64 build support and the AWS CLI. Authenticate through AWS CLI in the intended account. Set `CALLBACK_URL` to an HTTPS OAuth callback or a localhost development URL. The commands below update the Mumbai demo. For a new deployment, choose your own AWS profile, stack name and unique Cognito domain prefix. Set both clock offsets to zero for real time.

```sh
export AWS_PROFILE=ekphone
export AWS_REGION=ap-south-1
export AWS_DEFAULT_REGION="$AWS_REGION"
export CALLBACK_URL=http://localhost:3000/callback
export DOMAIN_PREFIX=ekphone-in-7c12f91b
export WORKER_MEMORY_MB=3008
export STACK_NAME=ekphone
export DEMO_OFFSET_SECONDS=127285
./deploy.sh --apply
```

Use a full release for changes to the solver, run expiry or worker timeout. Runs already in progress keep their stored expiry.

The script builds the Lambda image, deploys the registry stack, pushes an immutable tag and deploys the API and worker by image digest. Worker memory defaults to 3,008 MB. The stack outputs include `WebUrl`, `ApiUrl`, `SignInDomain`, `ClientId`, `UserPoolId`, `WebBucket` and `TableName`. A web Lambda serves private S3 files through the same API Gateway. Preserve `ExistingWebBucket` on updates that use a pre-existing bucket.

The full release also applies the EkPhone sign-in theme. To update only the hosted sign-in page of an existing stack, set `AWS_PROFILE`, `AWS_REGION` and `STACK_NAME` as above and run `./deploy.sh --apply-sign-in`. This uploads `infra/sign-in.css` and `infra/sign-in.png` to the stack's Cognito app client. The deployer needs `cognito-idp:SetUICustomization`.

### Frontend-only release

For an existing deployment, export the profile, region, stack name and clock offset as above. Skip `./deploy.sh --apply` for a frontend-only change. Run this block from the repository root in Bash.

```sh
(
set -euo pipefail
npm --prefix frontend ci
stack_output() { aws cloudformation describe-stacks --stack-name "$STACK_NAME" --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue | [0]" --output text; }
bucket=$(stack_output WebBucket)
domain=$(stack_output SignInDomain)
client=$(stack_output ClientId)
VITE_COGNITO_DOMAIN="$domain" VITE_COGNITO_CLIENT_ID="$client" \
  VITE_DEMO_OFFSET_SECONDS="$DEMO_OFFSET_SECONDS" npm --prefix frontend run build
aws s3 sync frontend/dist/ "s3://$bucket/" --exclude index.html
for page in index.html callback; do
  aws s3 cp frontend/dist/index.html "s3://$bucket/$page" --content-type text/html --cache-control no-cache
done
)
```

## Seed a school and prepare a demo

The public example works without seeding. Signed-in use requires a school, dates and account mappings. After [preparing the configuration](#prepare-school-data), run the following in the same shell as the AWS exports.

```sh
.venv/bin/python seed.py local/school.json --stack "$STACK_NAME" --apply
```

The seeder validates the roster and original timetable, compares existing configuration rows, then adds missing records, dates and account mappings. Rerun the same configuration after an interruption. Existing day locks and runs are preserved. Changed rosters, policies or links need a new dataset ID. Use distinct usernames for new account mappings.

For synthetic demo data only, choose a date with no plan started. Replace the sample dataset and date below before running. This writes random busy times to DynamoDB for households without answers.

```sh
.venv/bin/python demo.py D1 2026-12-21 --stack "$STACK_NAME"
```

Each write checks that the day is unlocked and the household has no existing answer. The fill stops if planning starts. Use a fresh date for each rehearsal. The fill script skips dates with any previous attempt, including failures.

## Run the web app

For sign-in, set `VITE_API_BASE`, `VITE_COGNITO_DOMAIN` and `VITE_COGNITO_CLIENT_ID` in `frontend/.env.local` from the stack outputs `ApiUrl`, `SignInDomain` and `ClientId`. Set `VITE_DEMO_OFFSET_SECONDS` to the stack’s `DemoOffsetSeconds` value. Restart Vite after editing. The example file points at Mumbai with a zero offset.

```sh
cd frontend
test -f .env.local || cp .env.example .env.local
npm ci
# Check .env.local before starting Vite.
npm run dev                  # http://localhost:3000
```

- Port 3000 and `/callback` must match the stack's `CallbackUrl` (`http://localhost:3000/callback`).
- Sign-in uses the Cognito Hosted UI (authorization code + PKCE). The role comes from the account created by `seed.py`.
- The API sends no CORS headers, so the browser calls `/v1/...` on port 3000 and Vite forwards it to `VITE_API_BASE`.
- Every date is a school day, and there are no time windows. Parents mark busy times and teachers confirm attendance at any hour until planning starts. If a run fails, answers reopen until the coordinator retries. Families see lessons once the plan is published.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Sign-in fails or redirects to the wrong page | Verify the client ID, domain, browser origin and registered callback. Use `http://localhost:3000` for local development. Sign in again after a 401. For a 403, check the account mapping and assigned role. |
| Wrong date or answers closed | Check the selected date and IST clock. Answers are locked during planning and after publication. Keep the frontend, API and worker offsets identical and fixed throughout a run. |
| A save or start has an uncertain result | The browser waits up to 15 seconds for sign-in token exchange, reads and saves, or 35 seconds for a plan start. After a lost write reply it reloads the day and checks the saved answer or new run ID. It never repeats the write automatically. If the warning remains, refresh and check the day before retrying. |
| A run appears stuck | Check the worker’s CloudWatch logs by run ID for status and stage timings. If the worker never finished, a GET or POST at or after the three-minute deadline marks the run expired. A retry uses the latest saved answers and the same earlier published days. |
| Deployment fails | Check the selected profile and region, CloudFormation stack events, Cognito domain availability and Lambda memory quota. For a frontend-only change, use the release steps above. |

## Remove a disposable AWS deployment

1. Confirm the AWS account, region and stack name. Save the stack outputs and back up any records you need. Deleting the application stack removes its Cognito pool and accounts.
2. In CloudFormation, delete the application stack first. After it finishes, delete its dedicated `<stack>-registry` stack if no other deployment uses it.
3. The templates retain the DynamoDB table, stack-created web bucket and ECR repository. Review these and any Lambda log groups for ongoing charges. Empty and delete only disposable resources you own. Leave shared buckets, repositories and active images in place.

## Team

| Contributor | Work |
| --- | --- |
| [Yuvraj Singh Sivia](https://github.com/yuvi451) · Team lead | AWS infrastructure, authentication, API, worker and publication safeguards |
| [Gurseerat Dhindsa](https://github.com/gurseeratkaur1) | CP-SAT model, fairness objectives, integration contracts and benchmarks |
| [Jaisonpreet Kaur](https://github.com/Jaison245) | Independent checker, end-to-end tests, demo video and submission |
| [Kabir Bhatia](https://github.com/kabir-bhatia) | React interface, sign-in experience, parent and teacher workflows and example walkthrough |
