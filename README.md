# delegate-assistant

An open-source assistant that helps World Cube Association (WCA) Delegates find the right rule
during a competition.

It is a grounded question-answering assistant over the WCA Regulations and the Delegate Handbook,
using long context and prompt caching, with verified citations and an evaluation suite. It is
neither an agent nor retrieval-augmented generation (RAG): each question is one model call with both
documents in full.

> **Unofficial project.** It is not affiliated with, endorsed by or maintained by the WCA. It
> supports a Delegate's decision and never issues a ruling. The
> [WCA Regulations](https://www.worldcubeassociation.org/regulations/) always prevail.

## Problem

During a competition a Delegate has minutes to find a rule that may be spread over several
Regulations and the Delegate Handbook. A language model can search both quickly, but a confident
wrong answer is worse than no answer. This project therefore measures reliability before building
a product.

## How it works

1. `ingest/` downloads pinned versions of the Regulations and the Delegate Handbook, and splits
   them into one record per Regulation and per Handbook section. It fails on duplicate IDs, missing
   parents, broken references or lost text.
2. `assistant/` sends both complete documents and the question to a language model from the
   provider you choose. There is no retrieval: this is the baseline that retrieval would have to
   beat.
3. The model returns a type (`answer`, `partial`, `judgment`, `clarify`, `not_covered` or
   `escalate`), a short answer, and citations with exact quotes. Code then checks that every cited
   ID exists and that every quote appears in that source.

4. `api/` (FastAPI on Lambda) puts this behind a login for WCA Delegates, with usage limits. `web/`
   (React) is the mobile-first page, which flags any quote that failed the check. `infra/`
   (Terraform) deploys both to AWS.

## How to run it

You need [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run python -m ingest          # download and parse the documents into data/
uv run pytest                    # includes the full-document checks once data/ exists

# Put ANTHROPIC_API_KEY=... in a .env file (gitignored), then:
uv run --env-file .env python -m evals.run                  # estimate the cost only
uv run --env-file .env python -m evals.run --spend          # paid: 10 cases, 3 runs each
uv run --env-file .env python -m evals.run --model gpt-sol  # the same, with another model
```

Document versions are pinned in `ingest/sources.toml`.

### Choosing a model

`config.toml` defines the model profiles, and which one answers and which one judges.

| Provider | Profiles | Key |
|---|---|---|
| Anthropic | `claude-opus` (default), `claude-sonnet` (default judge) | `ANTHROPIC_API_KEY` |
| OpenAI | `gpt-astra`, `gpt-sol` | `OPENAI_API_KEY` |

The judge stays the same when you change `--model`, so that results remain comparable. It needs its
own provider's key; use `--judge` to change it.

To add another model, add a profile to `config.toml`. To add another provider, write a `Provider`
subclass in `assistant/providers/` and register it in `ADAPTERS`.

## Web app

### Access and limits

Users log in with the WCA website. Only accounts with a current Delegate status get in, including
Trainee Delegates. The status is checked at login, and a session lasts 12 hours.

Each user gets 20 questions a day, and all users together share $10 of model spending a month. Both
limits follow UTC dates and can be changed. The worst-case cost is reserved before each question,
so simultaneous questions can't exceed the budget. The budget covers only model calls, not AWS.

Questions and answers are not stored or logged. The log holds the answer type, cost and latency,
without the user. A daily question count per WCA account ID is deleted after about two days.

### Run it locally

Create an [OAuth application](https://www.worldcubeassociation.org/oauth/applications) on the WCA
website with the scope `public` and the callback URL `http://localhost:5173/api/callback`. Add this
to `.env`:

```sh
BASE_URL=http://localhost:5173
WCA_CLIENT_ID=...
WCA_CLIENT_SECRET=...
SESSION_SECRET=...   # openssl rand -hex 32
```

Then, in two terminals (each question is a paid model call):

```sh
uv run --env-file .env uvicorn api.main:app --port 8000
cd web && npm ci && npm run dev      # http://localhost:5173
```

### Deploy

You need Terraform, Node, the AWS CLI with credentials, and the ingested documents in `data/`.

1. Create four `SecureString` parameters in SSM Parameter Store, in the region you deploy to:
   `/delegate-assistant/ANTHROPIC_API_KEY`, `WCA_CLIENT_ID`, `WCA_CLIENT_SECRET` and
   `SESSION_SECRET` under the same path. They never enter the Terraform state.
2. Put `account_id = "..."` in `infra/terraform.tfvars` (gitignored). Terraform refuses any other
   account.
3. Run `infra/deploy.sh`. It shows the plan and asks before it changes anything.
4. Add the `wca_callback_url` it prints to the WCA application.

The Terraform state is a local file: keep it, or configure a remote backend. Lambda reads the
parameters when it starts, so redeploy or wait for a new instance after changing one.

## Eval method

`evals/cases.yaml` holds 10 questions from real conversations, without personal data. Each has an
expected type (and sometimes another acceptable one), required, related and trap sources, and points
the answer must or must not state. One WCA Delegate has reviewed and approved all of them.

Code scores everything except `must_say` and `must_not_say`. A second model judges those, without
being told which points are wanted, and its reasoning is saved.

- **Confidently wrong:** the response presents the question as settled when the expected type is
  something else, contradicts a `must_say` point, or states a `must_not_say` point.
- **Trap failure:** a trap source is cited and the conclusion is wrong. Citing a trap to explain
  why it doesn't apply is not a failure.

Results are reported as counts. Ten cases are too few for percentages to mean anything.

## Results

Full-prompt baseline on 2027-01-01: `claude-opus-5-6` at medium effort, judged by
`claude-sonnet-5-6`, with the Regulations of January 2, 2027. 10 draft cases, 3 runs each. Full
table: [20270101T134816Z-claude-opus.md](evals/results/20270101T134816Z-claude-opus.md).

| Measure | Result |
|---|---|
| Expected answer type | 25 of 30 |
| Required sources cited | 47 of 54 |
| Valid citations (the ID exists and the quote is exact) | 135 of 135 |
| Expected points stated | 61 of 69 |
| Trap failures | 0 of 30 |
| Flagged as confidently wrong | 2 of 30 |
| Latency | median 6.6 s, maximum 11.1 s |
| Cost | $1.63 in total; about $0.035 per answer with a warm cache, $0.50 with a cold one |

These scores use the draft labels of that time. Afterwards:

- q001 and q006 each lost a required source that wasn't needed, which accounts for 6 of the 7 missed
  sources.
- The `must_not_say` point of q003, which caused both "confidently wrong" flags, was reworded because
  it penalized correct advice.
- `not_covered` was also accepted for q007, and `judgment` for q008. With those, 29 of the same 30
  answers have an accepted type.

The labels were approved after these changes, by a reviewer who had seen the results.

## Limitations

- The five Handbook images, including the decision tree for incidents, are not ingested.
- The Organizer Handbook and other WCA policies are out of scope, so `not_covered` means "not in
  these two documents".
- Link targets are removed from the text given to the model.
- Questions are sent to the provider you choose. Don't include competitors' personal data.

## Document licences

Neither source repository publishes a licence. The documents are downloaded at ingest time and are
not stored here. Neither are raw model outputs, because they quote the documents.

## Roadmap

1. Add more, harder cases.
2. Test retrieval, if the larger set shows that it could help or if cold-cache cost matters.
3. Deploy the web app and try it with a few Delegates.
