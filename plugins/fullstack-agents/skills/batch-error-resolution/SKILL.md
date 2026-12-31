---
name: batch-error-resolution
description: Fix several build, test, lint or type-check errors as one batch, then verify once. Not for a single isolated error.
---

# Several errors at once

1. List every error from one run.
2. Group them by cause: ten type errors are often one changed signature.
3. Fix all the causes, starting with those the others depend on.
4. Rerun the failing command once. New failures start a new list.

Do not rerun after each fix, and do not suppress an error to clear the list.
