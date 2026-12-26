# Buyer pilot plan (template: no buyer has agreed to this)

**Question the pilot answers:** on one line, does TITAN help planners choose an inspection window faster and with fewer decisions made on outdated inputs than the current method?

| Item | Proposal |
|---|---|
| Scope | One production line, 3 to 5 machines with vibration sensors, 6 weeks: 2 weeks shadow (TITAN observes, planners work as today), 4 weeks side by side |
| Data needed | Sensor export, shift calendar, machine states, quality counts, open work orders, spare stock with arrival dates, technician rota. File based; no write access to any plant system |
| Roles | 2 planners, 1 qualified operator as reviewer, 1 reliability engineer to label events |
| Mode | Offline only unless the buyer authorises a model in writing |

## Success thresholds, to be agreed and written down BEFORE the pilot starts

| Measure | Definition | Numerator / denominator | Proposed threshold (a target, not a result) |
|---|---|---|---|
| Time to a defensible window | Minutes from a changed input (late spare, absent technician) to a window the reviewer accepts | sum of minutes / number of change events | Median at least 30 % lower than the shadow period |
| Stale decisions | Approved requests acted on after their inputs changed | count / approved requests | Zero with TITAN |
| False alarms | Anomaly windows the reliability engineer labels "nothing there" | count / monitored shifts | No higher than the plant's current alarm rate |
| Missed events | Labelled events with no anomaly window before them | count / labelled events | Reported, no threshold in a first pilot |
| Planned output lost | Planned units lost to inspections actually carried out | units / inspections | Reported for both methods; no threshold |

Rules: identical events for both methods; every event counted, including the ones where TITAN was worse; the buyer's engineer owns the labels; inconclusive is an allowed outcome. Stop the pilot if TITAN's output is ever used to act on equipment without the plant's normal permit process.

Fewer than about 20 change events will not support a conclusion either way.
