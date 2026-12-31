---
name: celery
description: Python Celery workers — queues, routing, retries, background tasks, worker tuning and Celery debugging. Scheduled jobs use tasks-management.
---

# Celery workers

Follow the project's existing app, queue names and task registration. Scheduled jobs use `tasks-management`.

- `task_acks_late=True` with `task_reject_on_worker_lost=True` runs a task again after a crash, so the task must be safe
  to run twice.
- Set soft and hard time limits, and retry only transient errors, with backoff, jitter and a maximum.
- `worker_prefetch_multiplier=1` for long tasks. Give slow or bulk work its own queue.
- Set `result_expires`. Pass ids, not records, to a task.

On demand: [configuration](references/configuration-pattern.md), [task definition](references/task-definition-pattern.md).
