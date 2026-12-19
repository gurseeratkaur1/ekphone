# EkPhone

A weekly timetable that helps siblings share one phone when winter smog moves school online.

When smog moves Delhi classes online, brothers and sisters may all need the family's one phone at the same time. EkPhone uses each family's phone availability to suggest new lesson times for whole sections, so more children can join class.

Built for AWS Winter Hacks 2026.

## What's in this branch

| Folder | What it is |
|---|---|
| [scheduling_engine](scheduling_engine/README.md) | The solver, which builds the new timetable, and the independent checker, which recounts it before publishing. |
| [benchmarks](benchmarks/README.md) | 750-pupil results, the changed stress-test dataset, and a comparison with the `backend` branch. |

### Headline results

- **Stress test (750 pupils):** access goes from 80.73% to 97.13%, which is 492 more lesson offers.
- **Against the backend solver, busy day:** 109 more lesson offers (2,419 vs 2,310) and fairer results, within 60 seconds on 6 workers.
- **Checks:** every timetable passed both our checker and the backend's.

## Project documents

- [EkPhone — A school week on one shared phone.pdf](<EkPhone — A school week on one shared phone.pdf>): the pitch deck
- [EkPhone _ Product blueprint.pdf](<EkPhone _ Product blueprint.pdf>): the product blueprint

## Working together

1. Clone the repo: `git clone https://github.com/gurseeratkaur1/ekphone.git`
2. Make a branch for your work: `git checkout -b your-feature`
3. Commit, push, and open a pull request to `main`.
