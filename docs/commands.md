# Commands Reference

The plugin has two slash commands. Everything else is asked in plain language and routed to
skills by the session lead.

| Command | Description |
|---------|-------------|
| `/review` | Review code for quality, security, performance or pattern compliance |
| `/implementer` | Show or switch this session's implementer engine |

---

## /review

Review code for quality, security, and performance issues.

### Usage

```bash
# Review code quality
/review quality <path>

# Review security
/review security <path>

# Review performance
/review performance <path>

# Review pattern compliance
/review patterns <entity>
```

### Examples

```bash
# Review quality of product module
/review quality app/services/product_service.py

# Review security of entire API
/review security app/api/

# Review patterns for user entity
/review patterns user
```

### Output

- Issue identification with severity
- Code location references
- Specific fix recommendations
- Pattern violation details

---

## /implementer

Show or switch this session's implementer engine, the one `scripts/codex-task.sh` dispatches through.
`claude` sets implement model `claude-sonnet-5-6`; `codex` sets `gpt-6.1-sol`. Every other agent setting is kept.
In T3 it shows and sets the Code row of the `/fsa` routing table for the current thread instead.

```bash
/fullstack-agents:implementer          # show
/fullstack-agents:implementer codex
/fullstack-agents:implementer claude
```
