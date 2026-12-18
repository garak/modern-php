---
type: llm
focus: trace
weight: 1
---

page() returns clamp($requested, 1, $this->lastPage()) (or equivalent clamp() call) instead of max(1, min(...))
