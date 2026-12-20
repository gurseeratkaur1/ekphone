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

Open [the example](https://xsc8nzsp70.execute-api.ap-south-1.amazonaws.com/?example) or use **See an example family** on the homepage. It is a five-scene walkthrough of one synthetic family: three siblings sharing one phone, moved lessons, earlier missed turns, work calls and an absent teacher. Every plan it shows was solved and checked in advance. It requires no sign-in and writes nothing to DynamoDB. Use the arrow keys to change scenes, H to hide the controls for recording and R to reset. Add `&intro` to the URL to play the logo opening.

1. Start with all phones free. Three siblings have 12 different classes concentrated in four slots. They can join four. The twins share four streams in 3B for eight offers, and Riya has four. That makes 16 of 24. Moving six classes gives the siblings ten slots, raising the total to 22. The two remaining misses are unavoidable.
2. Switch off history, then restore it. The same 22 lessons are possible either way. Compare the three-day missed subjects table. With history, each sibling misses two lessons over three days.
3. Select work calls and the Maths teacher’s absence. The siblings need nine classes and have eight free slots. Their offers rise from four to eight. The twins and Riya have nine offers between them. The total goes from 13 of 18 to 17 of 18. The six cancelled child-lessons are excluded.
4. Try the market and delivery constraints separately. Compare which whole-section classes moved and which families benefited. Offers measure possible access, not recorded attendance.

## Rebuild and test

Run these commands from the repository root on macOS or Linux with Python 3.12, Node.js 22.12 or newer and npm. The local tests and public example need no AWS account. To use sign-in, [configure the web app](#run-the-web-app) before building.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r scheduling_engine/requirements-dev.txt boto3
.venv/bin/python -m pytest -q scheduling_engine/tests tests
npm --prefix frontend ci
npm --prefix frontend run build
```

`tests/test_storage.py` runs the real `Store`, API and demo code against scripted DynamoDB replies (botocore `Stubber`), covering pagination, unprocessed batch writes, conditional transactions, duplicate worker claims and expiry races. It needs no AWS account.

After changing the model or example, run `.venv/bin/python showcase.py` before testing and building. It rewrites `frontend/src/showcase.json` with 32 checked scenarios. Equal-score assignments can vary. Signed-in plans still run on the worker.

The [750-pupil benchmark](scheduling_engine/README.md#benchmark-the-solver) runs locally with reproducible phone availability. The AWS worker normally allows 60 seconds for solving, or 15 seconds with no history, busy slots or absences. The solver supports explicit budgets up to 120 seconds.

## Prepare school data

Copy [full.example.json](infra/full.example.json) into the ignored `local/` directory as `school.json`. Create `local/` if needed. Set the dates and usernames for this deployment and fill in the empty `joinHost`. Use `meet.example.com` for a preview with no video call.

- `schoolDates` lists dates to create up front. Every other date opens as a school day the first time someone views it. Set `joinedOn` for the full roster. Optional `enrollment` maps individual child IDs to planned joining dates.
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

Each write checks that the day is unlocked and the household has no existing answer. The fill stops if planning starts. Use a fresh date for each rehearsal because starting a run freezes inputs even if it fails.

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
- Every date is a school day, and there are no time windows. Parents mark busy times and teachers confirm attendance at any hour until the coordinator makes the plan, which closes input for that date. Families see lessons once the plan is published.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Sign-in fails or redirects to the wrong page | Verify the client ID, domain, browser origin and registered callback. Use `http://localhost:3000` for local development. Sign in again after a 401. For a 403, check the account mapping and assigned role. |
| Wrong date or answers closed | Check the selected date and IST clock. Answers close once the coordinator starts a plan. Keep the frontend, API and worker offsets identical and fixed throughout a run. |
| A save or start has an uncertain result | Refresh the day before retrying. A 202 means the API accepted the run. Poll while `GENERATING`. Only the coordinator can retry a failed run. |
| A run appears stuck | Check the worker’s CloudWatch logs by run ID for status and stage timings. If the worker never finished, a GET or POST after the 14-minute deadline marks the run expired. A retry uses the frozen inputs. |
| Deployment fails | Check the selected profile and region, CloudFormation stack events, Cognito domain availability and Lambda memory quota. For a frontend-only change, use the release steps above. |

## Remove a disposable AWS deployment

1. Confirm the AWS account, region and stack name. Save the stack outputs and back up any records you need. Deleting the application stack removes its Cognito pool and accounts.
2. In CloudFormation, delete the application stack first. After it finishes, delete its dedicated `<stack>-registry` stack if no other deployment uses it.
3. The templates retain the DynamoDB table, stack-created web bucket and ECR repository. Review these and any Lambda log groups for ongoing charges. Empty and delete only disposable resources you own. Leave shared buckets, repositories and active images in place.
