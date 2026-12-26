# llm-guardrails

Deterministic consent, opt-out, and emergency gates around LLM calls.

**Design principle: the model never makes a safety decision.** Consent is a
state machine. Opt-out is a keyword match. Emergencies bypass the funnel and
hand off to a human. Output validation is regex and length arithmetic. The LLM
is only ever asked to draft friendly text inside those rails — and when its
draft fails validation, it is asked once more; if that fails too, a safe
canned fallback ships instead. The escalation is in code, not in the prompt.

## The pipeline

```
inbound text
  -> gate order (opt-out > emergency > pending-consent reply)
  -> if gated: deterministic reply, the model is never called
  -> if pass and not opted in: ask consent, wait
  -> if opted in: LLM draft
       -> validate (price patterns, promise shapes, length cap)
       -> fail -> regenerate once -> fail again -> canned fallback
  -> log everything (append-only events on the conversation)
```

## What lives where

| Module | Responsibility |
|--------|----------------|
| `state.py` | `Conversation` + `ConsentState` machines; append-only event log |
| `gates.py` | Fixed-order inbound gates; the first match decides |
| `validators.py` | Output validation: price/promise/length, regenerate-then-fallback |
| `pipeline.py` | Orchestration; the single `draft` callable is the only LLM touchpoint |

## Behaviors worth calling out

- **Opt-out always wins**, from any state, checked before everything else
- **Emergencies short-circuit** opted-in status too — a flagged message gets
  the human emergency line, never a generated reassurance
- **Pending consent is not chat**: while a yes/no is pending, off-topic replies
  get a re-ask, not a conversation (no dark-pattern nagging — one re-ask)
- **The model never sees gated messages** — asserted by test, not by docs
- **Validation escalation is bounded**: exactly one regeneration, then the
  fallback. No loops, no prompt-hope
- **Every event is logged**: gate hits, regenerations, fallbacks, consents —
  the failure log the next training iteration should read

## Testing

24 behavioral tests, no network, no model, ~0.1s runtime. The suite asserts the
gate *order* (e.g. opt-out beats emergency), every state transition (including
the illegal ones), and the escalation ladder. The tests are the spec.

```bash
pip install -e ".[dev]"
pytest -q
```

## Using it

```python
from guardrails import Pipeline, Conversation

pipe = Pipeline(draft=my_llm_draft_function)

convo = Conversation(contact_id="customer-42")
out = pipe.handle(convo, "hi, can you help?")     # -> consent request
out = pipe.handle(convo, "yes")                   # -> opted in
out = pipe.handle(convo, "what do you charge?")   # -> validated LLM reply
```

`draft` is any callable from message text to draft reply — swap in your model,
your stub, or your product; the rails stay identical.

## License

MIT
