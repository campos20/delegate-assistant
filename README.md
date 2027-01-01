# delegate-assistant

An open-source assistant that helps World Cube Association (WCA) Delegates find the right rule
during a competition.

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

Later milestones will use `api/` (FastAPI on Lambda), `web/` (React, mobile-first) and `infra/`
(Terraform).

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

## Eval method

`evals/cases.yaml` holds 10 questions from real conversations, without personal data. Each has an
expected type, required, related and trap sources, and points the answer must or must not state.
All cases are still drafts.

Code scores everything except `must_say` and `must_not_say`. A second model judges those, without
being told which points are wanted, and its reasoning is saved.

- **Confidently wrong:** the response presents the question as settled when the expected type is
  something else, contradicts a `must_say` point, or states a `must_not_say` point.
- **Trap failure:** a trap source is cited and the conclusion is wrong. Citing a trap to explain
  why it doesn't apply is not a failure.

Results are reported as counts. Ten cases are too few for percentages to mean anything.

## Results

None yet: the baseline has not been run.

## Limitations

- **The 2027 Regulations are provisional.** They are pinned from the `draft` branch, because they
  were not on `official` on 2027-01-01.
- The five Handbook images, including the decision tree for incidents, are not ingested.
- The Organizer Handbook and other WCA policies are out of scope, so `not_covered` means "not in
  these two documents".
- Link targets are removed from the text given to the model.
- Questions are sent to the provider you choose. Don't include competitors' personal data.

## Document licences

Neither source repository publishes a licence. The documents are downloaded at ingest time and are
not stored here. Neither are raw model outputs, because they quote the documents.

## Roadmap

1. Run the baseline and review the cases.
2. Test retrieval, if the baseline shows that it could help.
3. API, web app and infrastructure.
