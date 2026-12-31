# Escalated investigation

For a reported symptom that recurred, hurts real users or production, contradicts the metrics, survived a fix, or whose
earlier conclusion the user disputes. The aim is a conclusion that holds, not a longer search: do each duty once, with
the cheapest check that settles it, and skip none silently. A credible report is enough to begin; a reproduction is needed
to prove a cause, not to look for one. Change code only when the user asked for a change.

## Duties

1. **History.** List the earlier reports, conclusions, fixes and rejected explanations, with the evidence behind each.
   `fsa-sessions find --here --days 365 --replies <terms>` shows the user's earlier words and the replies that still exist;
   also the host's thread search, `git log` and project memory. Older replies expire: say when one is gone. An earlier
   conclusion is a claim to test, not a starting point.
2. **Path.** Trace every component between the source and the person who reports the symptom, in the reported direction.
   Mark each hop measured or not measured.
3. **Metric check.** For every metric, log or recording you rely on: what it measures, at which hop, in which direction,
   and whether it would change if the symptom were real. One that would not change says nothing about the symptom.
4. **Control check.** A comparison that shares the fault hides it: other users on the same server, a "clean" baseline
   from the same build. Compare with an independent reference or an expected value.
5. **Correlation.** Combine runtime evidence, source findings and a controlled reproduction. Name each that is missing.
   A plausible mechanism, a matching total or a simulation on its own does not show that it happened to the reported cases.
6. **Sufficiency.** Does the cause account for who is affected, the direction, the timing and the amount? Calculate the
   amount where the evidence allows. If a part is left over, keep looking or report it as unexplained.
7. **Independent investigation**, required when an earlier conclusion failed: the user disputes it, the symptom returned
   after a dismissal, or a fix did not hold.

## The independent investigation

Give one fresh worker the reported symptom, where the evidence is, the access limits and duties 2 to 6. Ask for its own
explanation, the alternatives it ruled out and what it could not explain: this is the one brief that asks why. Leave out
the earlier conclusions, your own explanation and any suspected component, also where the user's words name them; say only
that earlier conclusions exist, are not to be looked up and will be compared afterwards. It must start without this conversation; if the host
passed it on, say that the check was not blind. It delegates nothing further.

Use the delegation, model, effort and timing the session's own rules and the host give; this procedure sets none of them.
Compare both results against the source and settle each contradiction yourself: the conclusion stays yours. If no worker
can run, or it found no cause, say so; matching totals do not confirm your cause.

## Outcomes

Report exactly one, on its own line: `Outcome: <name>`. Beside it give its scope, what was not measured, and what
observation would change it.

| Outcome | Minimum evidence |
|---|---|
| Root cause proven | Mechanism, evidence that ties it to the reported cases, and duty 6 leaves nothing over |
| Partial cause proven | One mechanism tied to reported cases; the unexplained part is stated |
| Symptom reproduced, cause unknown | The reproduction, and the explanations ruled out |
| Symptom not reproduced, investigation inconclusive | What was tried, what is missing, the next observation needed |
| Evidence supports absence within a defined scope | A check shown able to detect this symptom covered that scope and found nothing |

Missing evidence is not evidence of absence. Normal logs, recordings or metrics alone never support the last outcome,
and neither does a failed reproduction. Do not clear a single component beyond what the check measured there.

Describe a mitigation for affected users as soon as you know one, without waiting for the cause; build nothing the user did
not ask for.

## Stopping

Stop when an outcome has its minimum evidence and no permitted, proportionate check is likely to change it, or when the
user says stop.
Unavailable evidence is reported as missing; never work around an access limit to get it. A request to close the matter
does not change the outcome: close it if the user decides to, and record the outcome as it stands.
