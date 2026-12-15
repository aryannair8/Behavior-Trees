# Behavior Trees for a Campus Delivery Robot

**Student name:** Aryan Nair  **Registration number:** 24215204
**Course:** BDA403-6N Agentic AI, class 6BDA

A `py_trees` behavior tree drives a delivery robot: recharge when the battery is low, otherwise pick up a parcel, travel to the staff room (handling obstacles), deliver it and return to the dock. All state lives on the py_trees blackboard.

## Setup and run
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python lab7_behavior_tree.py            # structure + all three scenarios (20 ticks each)
python lab7_behavior_tree.py obstacle   # one scenario: normal | low_battery | obstacle
python lab7_behavior_tree.py all --delay 0.5   # 0.5 s between ticks, as in the lab brief
```
Graphviz is optional. Without it the ASCII tree is used as the diagram (`screenshots/tree_diagram.png`).

## Tree design (Tasks 1 and 3)
![tree](screenshots/tree_diagram.png)

| Node | Type | Purpose |
|---|---|---|
| Root | Selector (no memory) | Priorities re-checked every tick: Recharge, then Deliver, then Idle |
| Recharge | Sequence | `Not(BatteryOK)` then `GoToDock`; only runs when the battery is low |
| Deliver | Sequence | ParcelAvailable, PickParcel, guarded trip, DeliverParcel, ReturnToDock |
| ClearOrReroute | Selector | `PathClear`, else `WaitOrReroute` (wait one tick, then take the longer route) |
| TryRoute | Sequence | ClearOrReroute then MoveToDestination |
| Idle | Action | Nothing left to do |

**Conditions:** BatteryOK, ParcelAvailable, PathClear. **Actions:** GoToDock, PickParcel, MoveToDestination, DeliverParcel, ReturnToDock (plus WaitOrReroute and Idle). Every `update()` returns SUCCESS, FAILURE or RUNNING.

**Decorators (why each is used)**
- **Inverter** on BatteryOK: the condition means "battery is fine", but the Recharge branch must proceed only when it is *not* fine.
- **Retry(3)** around the trip: if the trip fails (for example blocked again) the robot re-plans and tries up to 3 times instead of giving up.
- **Timeout(30 s)** around the Retry: a stuck trip is aborted so the Root can re-decide.

## Blackboard (Task 2)
Keys: `battery`, `parcel_status` (waiting, picked, delivered), `obstacle`, `position`, `route`, plus a `charging` latch. Behaviours declare READ/WRITE access to each key they use and never touch globals. `MoveToDestination` returns RUNNING for 5 ticks and drains 4% battery per tick; the alternate route costs an extra 5%.

Design detail: `BatteryOK` latches `charging` once the battery drops below 20% and releases it at 100%. Without the latch the robot left the dock as soon as it passed 20% (it did this in my first run) and the flip-flop around the threshold left it with a barely charged battery.

## Tick loop and visualisation (Task 4)
`tree.tick()` runs 20 times per scenario and prints `py_trees.display.unicode_tree(root, show_status=True)` after each tick. Legend: `[*]` RUNNING, `[v]` SUCCESS, `[x]` FAILURE, `[-]` not ticked. Full output of all 60 ticks is in `screenshots/full_run.txt`.

## Scenario results (Task 5)
| Scenario | Start | Result | Evidence |
|---|---|---|---|
| a) Normal delivery | battery 90%, path clear | Delivered in 5 ticks, back at dock, battery 70% | `screenshots/scenario_a_normal.png` |
| b) Low battery | battery 15% | Recharged for 4 ticks (15, 55, 95, 100%), then delivered; final battery 80% | `screenshots/scenario_b_low_battery.png` |
| c) Obstacle | battery 90%, path blocked | Waited 1 tick, switched to alternate route (-5%), delivered; final battery 65% | `screenshots/scenario_c_obstacle.png` |

After delivery the parcel is gone, so ParcelAvailable fails and the Root falls through to `Idle` for the remaining ticks.

### How did the tree react, and BT vs FSM (about 170 words)
In (a) the Recharge branch failed instantly because the battery was fine, so the Selector moved on to Deliver and ran the trip tick by tick. In (b) the same Recharge branch succeeded first, so the robot charged before touching the parcel, and the latch kept it charging until full. In (c) PathClear failed, so the inner Selector fell back to WaitOrReroute, cleared the obstacle and the trip continued on the longer route. No code changed between scenarios; only blackboard values did.

A behavior tree is easier to extend than a finite state machine because behaviours are modular and reusable and priorities are explicit. Adding "avoid wet floor" means inserting one branch at the right position in the Selector. In an FSM every new state needs transitions to and from many existing states, so the number of edges grows quickly. Because the Root is re-evaluated every tick, emergencies such as low battery pre-empt a running delivery without extra transition wiring. Decorators add retry and timeout behaviour around any node without editing it.

## Files
```
lab7_behavior_tree.py   tree, behaviours, scenarios, tick loop
make_screenshots.py     renders screenshots/full_run.txt to PNG
screenshots/            three scenario runs, tree diagram, full text output
delivery_tree.dot       Graphviz source of the tree
requirements.txt
```
