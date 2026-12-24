## Codex runtime binding

Follow the bundle's `AGENTS.md` and `fullstack-agents-task-flow`: Codex leads,
Claude audits bounded diffs through `scripts/handoff.py`. Read only relevant
skill sections once. Existing user authorization wins over historical approval
steps. Native Codex roles replace Claude tools/dispatchers/hooks below. Bundle
paths resolve from the bundle; skill paths resolve beside `SKILL.md`. Validate
explicitly; do not assume historical hooks or dashboards are running.

# Implementer Command

Show or switch the implementer engine that `scripts/codex-task.sh` dispatches through for the CURRENT session,
and print the script's output verbatim. With no argument it only shows the current setting.

```bash
python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/lib/agent_config.py" implementer ${ARGUMENTS}
```

Valid arguments: `claude` (implement model `claude-sonnet-5-6`) or `codex` (implement model `gpt-6.3-astra`).
Any other argument is refused by the script; do not retry with another value.

In T3 the `/fsa` routing table is the only source: this command shows its Code row, and a switch sets that row
for the current thread. The rest of this section applies outside T3.

The switch writes the session's agent settings (`~/.claude/fullstack-agents/agents/session-<sid>.json`), the
same file and the same `agent_config.set_implementer` call as the Office's Agent settings Implementer control;
every other setting is kept. The session is the one named by `FSA_SESSION_PIN` (what the dispatcher reads),
else `CLAUDE_CODE_SESSION_ID`. It takes effect from the next dispatch; a brief's `IMPLEMENTER:` line still wins
for that brief.
