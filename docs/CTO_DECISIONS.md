# CTO decisions

> **Retired in the simplified FSA (R4321).** The code this page describes is removed; the page is kept as history.

The Claude plugin hosts the board. Codex and Opus contribute advice through their local CLIs.
The web dashboard and terminal share the existing CTO coordination log on each host.
From the repository root, make the commands available for the current shell.

```bash
export PATH="$PWD/plugins/fullstack-agents/scripts:$PATH"
fsa status
fsa start
fsa-dashboard start
```

## Coordinate work from the dashboard

Open the printed private URL, select the host and choose **CTO** in the top-left menu.
In Office, select the CTO to open the same workspace directly. Right-click the CTO for **All session tasks** or usage details.
If necessary, select **Start CTO**. The selected host needs the updated dashboard.

1. Describe the goal and project. Choose **Plan** to ask for owners, dependencies and parallel work before dispatch.
2. Check the draft and choose **Send to CTO**. The shortcuts prepare editable messages.
3. After reviewing the plan, use **Delegate** for automatic routing or **Delegate via CTO** beside a specific session. Describe the work and send the request.
4. Use **Follow up** beside an open request, **Status** for an overview, or **Review** to request evidence for a named job.
5. Select a session name to inspect it or use its terminal directly. Close the panel to return to your draft.

In **CTO → Decisions** or **Agents → Decisions**, expand **Sessions waiting for you**
to open an existing session, or **Requests** to add a question to a CTO request. The session
section appears when there are waiting cards. A linked host needs the updated dashboard too.
If the CTO is already running with an older role, its instructions update on a fresh session.

## Choose models for CTO chat

Open **CTO → Models** to change the primary specialist and optional reviewer for each task type on the selected host.
Choose **No reviewer** to skip the additional review. **Restore defaults** previews the initial rules. Choose
**Save settings** to persist them. Other open dashboards pick up changes on reload.

The **Auto** line above the message uses English keywords and the CTO shortcuts. Check the preview for mixed or
non-English requests. Expand it to change the category, primary or reviewer just for this message, or select
**CTO only**. A successful send clears the override. Status shortcuts stay with the coordinator by default.

The CTO receives the selected route with the request. The coordinator or delegated lead invokes the selected
specialist and requests any optional review. A sent request confirms delivery to the CTO only. Check its report
for the models actually used. The coordinator's model, direct session settings and the Decisions consultation
pair are unchanged. Model availability depends on each host's CLI access.

## Ask for two opinions

In CTO chat, ask “Have Codex and Opus independently review the storage choice for this request.”
In the dashboard, expand **Consult models**, choose the mode, add any necessary context and
select **Ask both models**. From the CLI use the request ID from the CTO host, then the decision
ID returned by `ask`. The following IDs are examples.

```bash
fsa inbox
fsa ask R42 'Which storage option suits this queue?'
fsa consult D107 --mode independent --context 'Single region, 100 events per minute. Compare Redis and PostgreSQL.'
fsa decision D107
fsa answer D107 'Use PostgreSQL. Revisit if the latency target changes.'
fsa proof R42 'Queue changes in abc123' '42 tests passed' 'Review pending' 'artifacts/queue.png'
```

| Mode | Process | Calls including Codex synthesis |
| --- | --- | --- |
| second (default) | Codex proposes and Opus critiques | 3 |
| independent | Each gets the same question and context separately | 3 |
| debate | Both challenge the first round | 5 |
| consensus | Both look for common ground and preserve disagreements | 5 |

Both CLIs must be signed in. The plugin uses the existing `cc` shell alias for Claude and
`codex exec` for Codex. Each call times out after 150 seconds. Each Opus call has a USD 1
budget setting. Codex uses its CLI default with user configuration ignored. Consultation
is explicit and consumes provider usage. Only include information suitable for both providers.
The prompt includes the question, supplied context, instructions and relevant model replies.
Avoid secrets in arguments, browser entries and logs. No automatic repository upload is needed.

One web review can run per dashboard process. Closing the browser leaves it running.
Restarting the server interrupts it. CLI reviews are separate. A decision can only be
answered once. If answered elsewhere during a review, the late review is discarded.
Answers, completed reviews and reported proof persist in the host log. Artifact references
are text. The dashboard does not upload files or verify claims about tests or approval.

Saving an answer attempts to notify the running host CTO by decision ID. The CTO reads the
record and relays the answer to the active owner. If unavailable, ask the CTO to read the
decision when it resumes. A notice is best effort. Existing permission gates still apply.

## Measure before tuning

`fsa metrics` shows cumulative delivery and latency. After five minutes an unconfirmed
attempt is stale. Check the target before retrying. A verified capture acknowledges receipt
only. A transport that skips prompt capture may leave an unconfirmed delivery.
`fsa trends --days 14` compares two consecutive rolling windows. Completions count on
completion date, answers on answer date. Missing percentiles are null. Historical requests
predating instrumentation have no receipt data. Compare p90 with sample size, rework and
findings. A repeated dispatch is a signal to investigate, not proof of misrouting.

## Opt-in planning

Run `fsa plan jobs.json --limit 2` in one checkout. Use explicit relative files and prerequisite IDs.

```json
[
  {"id":"api","files":["backend/api.py"]},
  {"id":"ui","files":["web/page.tsx"]},
  {"id":"verify","files":["tests/integration.py"],"after":["ui","api"]}
]
```

The planner returns ordered batches. It checks declared conflicts and caps the batch size.
The CTO dispatches batches and checks live capacity and prerequisite results. The planner
does not reserve files, infer undeclared dependencies or start processes itself.

Run `fsa remember D107 backend/api.py` from the project to associate an answer with file
hashes. Run `fsa recall` from that same directory. Missing or changed files mark the entry
stale. Reassess it before saving a new association.

Record actual model attempts with `fsa outcome ui codex 0.12 pass --findings 0 --rework 0`.
Cost uses a consistent unit of your choice. Record failures with `fail` as well.
`fsa recommend ui` compares cost per success including failed attempts. At least two models
must each have five attempts and an 80% pass rate. Treat recommendations as advisory.
Use comparable categories and check the reported rework and findings before changing models.
