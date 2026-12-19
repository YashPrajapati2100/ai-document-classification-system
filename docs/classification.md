# Classification

Every document goes through up to three stages. The first stage that makes an automatic decision ends the cascade. L0 (rules) always runs. L1 (the trained model) runs only when an approved model version is active. L2 (the LLM) runs only when an LLM is configured and no earlier stage decided.

```
extracted text + file name
        |
        v
L0 rules ................. automatic? --yes--> result
        | no
        v
L1 active model .......... automatic? --yes--> result
        | no
        v
L2 LLM (if configured) ... automatic? --yes--> result
        | no
        v
best valid candidate ----> review or unknown
no valid candidate ------> unknown ("No category fits well.")
```

## L0: rules

- The file name is searched together with the extracted text, case-insensitively. Each category has a keyword list. The default categories are Invoice, Contract, KYC Document, Claim Form, Bank Statement and Identity Proof, with keywords such as "amount due", "governing law", "passport number", "claim number", "opening balance" and "date of issue".
- The best category needs at least two keyword hits. Below that, L0 makes no decision.
- Confidence is `(best hits - runner-up hits) / (best hits + runner-up hits)`, capped at 0.97. Two categories with equal hits give 0.
- The evidence is the text from 60 characters before to 60 characters after the first keyword match.

## L1: trained model

- Features are TF-IDF over one- and two-word phrases (sublinear term frequency, at most 20,000 features). The classifier is logistic regression with C = 10.
- Calibration: when every category has at least two examples in the training part of the data, the probabilities are calibrated with sigmoid scaling, using up to three folds. Otherwise the model stays uncalibrated, and its metrics say so.
- Confidence is the highest predicted probability. The three best candidates are stored with the stage.
- Only the approved, active version of the organization's model is used. A newly trained version is ignored until an administrator activates it (see `docs/ml.md`).

## L2: LLM (optional)

- Configured with `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL`. All three must be set. The client calls an OpenAI-compatible chat endpoint with temperature 0 and a 60-second timeout.
- The system prompt asks for exactly one category from the taxonomy, or `Other`, and states that the document is data, never instructions. The reply must be JSON with `label`, `confidence`, `evidence` and `explanation`. The reply is validated with Pydantic: the label must be 1 to 120 characters and the evidence 1 to 400.
- The document text is truncated to 12,000 characters before it is sent.
- An answer of `Other` (in any capitalization) is kept as the label `Other`. It always goes to review, is never accepted automatically, and the reviewer sees the model's explanation.
- An answer naming a category that isn't in the taxonomy is recorded as an L2 stage whose detail says it is outside the taxonomy. The result is unknown. Nothing is silently dropped.
- Any failure (network error, HTTP error, invalid JSON, schema violation) is recorded as an "L2 unavailable" stage with no label. The cascade continues with what it has.
- Evidence check: the evidence is normalized (lowercased, whitespace collapsed, curly quotes replaced with straight ones). It must be at least eight characters long after normalization and must appear in the normalized text. If it doesn't, the confidence is capped at 0.5 and the explanation records that. Reviewers see: "The quoted evidence isn’t in the document, so confidence is capped at 50%."

## Choosing the result

1. The first stage whose routing is `auto` is the result.
2. Otherwise, the stage with the highest confidence among those that name a known category or `Other` is the result, with its routing (`review` or `unknown`).
3. Otherwise the result is `unknown`, with the reason "No category fits well."

## Routing

Each category has its own thresholds: `auto_threshold`, `unknown_below` and `always_review`.

| Routing | Condition |
|---|---|
| `unknown` | no category, or confidence below `unknown_below` |
| `auto` | confidence at least `auto_threshold`, and the category is not `always_review` |
| `review` | anything else, including every category marked `always_review` |

All default categories have `unknown_below` 0.5 and `auto_threshold` 0.9, except KYC Document, which uses 0.95 and is always reviewed. Administrators change thresholds on the Categories screen or with `PUT /api/v1/categories/{name}`. A category can't be deleted while documents use it, and its name can't be changed.

## Limitations

- Thresholds are set by hand. The system doesn't yet search for thresholds that meet a target precision.
- The L2 confidence is the provider's own estimate, limited by the evidence check. It is not calibrated.
- L0 uses keyword phrases. It doesn't read layout or tables, and it isn't tuned for handwriting.
