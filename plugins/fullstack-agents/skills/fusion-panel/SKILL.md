---
name: fusion-panel
description: Independent parallel passes on one high-stakes question, then one synthesis — architecture choices, risky migrations, security changes, stubborn bugs.
---

# Independent passes on a costly decision

Use it when being wrong is expensive and ordinary investigation leaves a real trade-off: architecture, a risky migration,
security, a cause that stays unclear. Not for routine work. A disputed conclusion uses the escalated procedure of `debug`
instead.

1. Write one self-contained question: the decision, the context, the constraints and what a good answer covers.
2. Get two or three passes that do not see each other, each with its own lens (correctness, failure and risk,
   simplicity). In T3 the host's delegation and its routes run them; elsewhere use
   `scripts/fsa-worker run --role generic --prompt-file <file>`.
3. Check the claims that decide the matter against their source, then judge which reasoning holds. Do not average.

Report the recommendation and its confidence first, then agreement, contradictions and what nobody covered. When the
passes do not converge, give the user the trade-off.
