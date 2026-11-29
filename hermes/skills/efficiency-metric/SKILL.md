---
name: efficiency-metric
description: Track user clarification count before closing a plan item. Logs `user_clarifications` metric as DOM claim with purpose="metric", stores per-item count, reports avg_clarifications_per_item at close.
category: metrics
tags: [efficiency, metric, clarification, counter, retrospective]
metadata:
    provides: [metric, efficiency, retrospective]
---

# Efficiency Metric — User Clarifications Per Plan Item

## What It Measures

**`user_clarifications_per_plan_item`** — number of user-provided clarifications, corrections, or additional explanations before a plan item is approved and closed.

High value (>3) = plan item was underspecified. Low value (0–1) = contract was clear on first attempt.

## Data Format

Stored as DOM claim with `purpose="metric"`:

```
dom_annotate(claim_id=<plan-item>, kind=property, name=metrics,
  value=[{"name": "user_clarifications", "value": N, "unit": "messages", "item": "<plan-item-title>"}])
```

Or as JSON file `docs/metrics/efficiency-metrics.json`:

```json
{
  "items": [
    {
      "plan_item": "<id>",
      "title": "<title>",
      "status": "open|closed",
      "user_clarifications": 0,
      "closed_at": null
    }
  ],
  "summary": {
    "total_items": 0,
    "total_clarifications": 0,
    "avg_clarifications_per_item": 0.0
  }
}
```

## How to Track

1. **At plan item start** — create entry with `"user_clarifications": 0`.
2. **On each user clarification** — increment counter. A clarification is any user message that adds specification, corrects understanding, or answers an agent's question.
3. **At plan item close** — finalize value, append to summary.
4. **In closing report** — include `avg_clarifications_per_item`.

## Acceptance Criteria

- [ ] Metric file exists at `docs/metrics/efficiency-metrics.json`
- [ ] Counter increments on user clarification events
- [ ] Closing report includes `avg_clarifications_per_item`
- [ ] Empty state: file with zero items is valid