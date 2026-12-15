"""Lab 7: Behavior tree for a campus delivery robot (py_trees).

Run:
    python lab7_behavior_tree.py                 # all three scenarios
    python lab7_behavior_tree.py normal          # one scenario: normal | low_battery | obstacle
    python lab7_behavior_tree.py all --delay 0.5 # 0.5 s between ticks (lab spec); default is 0
"""
import argparse
import sys
import time

import py_trees
from py_trees.common import Access, Status

LOW_BATTERY = 20  # percent, below this the robot must recharge first
TICKS = 20


# ----------------------------------------------------------------------------
# Base class: every behaviour talks to the shared blackboard, never to globals.
# ----------------------------------------------------------------------------
class RobotBehaviour(py_trees.behaviour.Behaviour):
    """Registers the blackboard keys listed in `reads` / `writes`."""

    reads: tuple = ()
    writes: tuple = ()

    def __init__(self, name):
        super().__init__(name)
        self.bb = self.attach_blackboard_client(name=name)
        for key in self.reads:
            self.bb.register_key(key=key, access=Access.READ)
        for key in self.writes:
            self.bb.register_key(key=key, access=Access.WRITE)


# ------------------------------- Conditions ---------------------------------
class BatteryOK(RobotBehaviour):
    """FAILURE below 20%, and stays FAILURE (latched) until fully recharged.

    The latch (blackboard key `charging`) stops the robot leaving the dock the
    moment it crosses 20%, which would make it flip-flop around the threshold.
    """

    reads = ("battery", "charging")
    writes = ("charging",)

    def update(self):
        if self.bb.battery < LOW_BATTERY:
            self.bb.charging = True
        elif self.bb.battery >= 100:
            self.bb.charging = False
        self.feedback_message = f"battery={self.bb.battery}%" + (" (charging latch on)" if self.bb.charging else "")
        return Status.FAILURE if self.bb.charging else Status.SUCCESS


class ParcelAvailable(RobotBehaviour):
    """True while there is a parcel still waiting or on board (job not finished)."""

    reads = ("parcel_status",)

    def update(self):
        ok = self.bb.parcel_status in ("waiting", "picked")
        self.feedback_message = f"parcel={self.bb.parcel_status}"
        return Status.SUCCESS if ok else Status.FAILURE


class PathClear(RobotBehaviour):
    reads = ("obstacle",)

    def update(self):
        self.feedback_message = "path blocked" if self.bb.obstacle else "path clear"
        return Status.FAILURE if self.bb.obstacle else Status.SUCCESS


# -------------------------------- Actions -----------------------------------
class GoToDock(RobotBehaviour):
    """Drive to the dock (1 tick) and charge +40% per tick until full."""

    reads = ("position",)
    writes = ("battery", "position")

    def update(self):
        if self.bb.position != "dock":
            self.bb.position = "dock"
            self.feedback_message = "driving to dock"
            return Status.RUNNING
        self.bb.battery = min(100, self.bb.battery + 40)
        self.feedback_message = f"charging, battery={self.bb.battery}%"
        return Status.SUCCESS if self.bb.battery >= 100 else Status.RUNNING


class PickParcel(RobotBehaviour):
    reads = ("parcel_status",)
    writes = ("parcel_status", "position")

    def update(self):
        # Idempotent: if already picked (e.g. after a recharge detour) just succeed.
        if self.bb.parcel_status == "waiting":
            self.bb.position = "office"
            self.bb.parcel_status = "picked"
            self.feedback_message = "parcel picked up at office"
        return Status.SUCCESS


class WaitOrReroute(RobotBehaviour):
    """Obstacle handler: wait one tick, then take the alternate (longer) route."""

    reads = ("battery", "route")
    writes = ("obstacle", "route", "battery")

    def initialise(self):
        self.waited = False

    def update(self):
        if not self.waited:
            self.waited = True
            self.feedback_message = "waiting for obstacle to clear"
            return Status.RUNNING
        self.bb.obstacle = False
        self.bb.route = "alternate"
        self.bb.battery = max(0, self.bb.battery - 5)  # longer route costs extra battery
        self.feedback_message = "switched to alternate route (-5% battery)"
        return Status.SUCCESS


class MoveToDestination(RobotBehaviour):
    """RUNNING for 5 ticks, draining 4% battery per tick."""

    STEPS = 5
    reads = ("battery", "obstacle")
    writes = ("battery", "position")

    def initialise(self):
        self.step = 0

    def update(self):
        if self.bb.obstacle:  # safety: never drive into a blocked path
            self.feedback_message = "blocked!"
            return Status.FAILURE
        self.step += 1
        self.bb.battery = max(0, self.bb.battery - 4)
        self.bb.position = f"corridor {self.step}/{self.STEPS}"
        self.feedback_message = f"moving {self.step}/{self.STEPS}, battery={self.bb.battery}%"
        if self.step >= self.STEPS:
            self.bb.position = "staff room"
            return Status.SUCCESS
        return Status.RUNNING


class DeliverParcel(RobotBehaviour):
    reads = ("position",)
    writes = ("parcel_status",)

    def update(self):
        self.bb.parcel_status = "delivered"
        self.feedback_message = "parcel delivered"
        return Status.SUCCESS


class ReturnToDock(RobotBehaviour):
    writes = ("position",)

    def update(self):
        self.bb.position = "dock"
        self.feedback_message = "back at dock"
        return Status.SUCCESS


class Idle(RobotBehaviour):
    """Fallback when nothing is left to do."""

    def update(self):
        self.feedback_message = "nothing to do"
        return Status.SUCCESS


# ------------------------------- Tree design --------------------------------
def build_tree():
    # Inverter: BatteryOK succeeds when the battery is fine, but the recharge
    # branch must only proceed when the battery is LOW, so we invert the check.
    needs_recharge = py_trees.decorators.Inverter(name="Not", child=BatteryOK("BatteryOK"))
    recharge = py_trees.composites.Sequence(
        name="Recharge", memory=False, children=[needs_recharge, GoToDock("GoToDock")]
    )

    # Selector: if the path is blocked, fall back to waiting/re-routing.
    clear_or_reroute = py_trees.composites.Selector(
        name="ClearOrReroute", memory=False, children=[PathClear("PathClear"), WaitOrReroute("WaitOrReroute")]
    )
    try_route = py_trees.composites.Sequence(
        name="TryRoute", memory=True, children=[clear_or_reroute, MoveToDestination("MoveToDestination")]
    )
    # Retry: if the trip fails (e.g. blocked again) re-plan and try again, up to 3 times.
    retry_move = py_trees.decorators.Retry(name="Retry(3)", child=try_route, num_failures=3)
    # Timeout: a stuck trip must not run forever; abort and let the tree re-decide.
    guarded_move = py_trees.decorators.Timeout(name="Timeout(30s)", child=retry_move, duration=30.0)

    deliver = py_trees.composites.Sequence(
        name="Deliver",
        memory=False,
        children=[
            ParcelAvailable("ParcelAvailable"),
            PickParcel("PickParcel"),
            guarded_move,
            DeliverParcel("DeliverParcel"),
            ReturnToDock("ReturnToDock"),
        ],
    )
    # Root Selector (memory=False): children re-checked in priority order every tick,
    # so Recharge pre-empts delivery whenever the battery drops below 20%.
    root = py_trees.composites.Selector(
        name="Root", memory=False, children=[recharge, deliver, Idle("Idle")]
    )
    return root


# ------------------------------- Scenarios ----------------------------------
SCENARIOS = {
    "normal": dict(title="a) Normal delivery", battery=90, obstacle=False),
    "low_battery": dict(title="b) Low battery at the start", battery=15, obstacle=False),
    "obstacle": dict(title="c) Obstacle on the path", battery=90, obstacle=True),
}


def init_blackboard(battery, obstacle):
    py_trees.blackboard.Blackboard.storage.clear()
    bb = py_trees.blackboard.Client(name="Setup")
    for key in ("battery", "parcel_status", "obstacle", "position", "route", "charging"):
        bb.register_key(key=key, access=Access.WRITE)
    bb.battery = battery
    bb.parcel_status = "waiting"
    bb.obstacle = obstacle
    bb.position = "office"
    bb.route = "main"
    bb.charging = False
    return bb


def run_scenario(key, delay=0.0):
    cfg = SCENARIOS[key]
    bb = init_blackboard(cfg["battery"], cfg["obstacle"])
    root = build_tree()
    tree = py_trees.trees.BehaviourTree(root)
    tree.setup(timeout=5)

    print("=" * 72)
    print(f"SCENARIO {cfg['title']}  (start battery={cfg['battery']}%, obstacle={cfg['obstacle']})")
    print("=" * 72)
    for tick in range(1, TICKS + 1):
        tree.tick()
        print(f"\n--- tick {tick:02d} | battery={bb.battery}% position={bb.position} "
              f"parcel={bb.parcel_status} route={bb.route} ---")
        print(py_trees.display.unicode_tree(root, show_status=True))
        if delay:
            time.sleep(delay)
    print(f"\nFINAL: parcel={bb.parcel_status}, position={bb.position}, battery={bb.battery}%, route={bb.route}\n")
    return bb


def print_structure():
    print("TREE STRUCTURE")
    print(py_trees.display.unicode_tree(build_tree()))
    try:
        py_trees.display.render_dot_tree(build_tree(), name="delivery_tree")
        print("Rendered delivery_tree.png / .svg / .dot")
    except Exception as exc:  # Graphviz not installed: the ASCII tree above is the diagram
        print(f"(Graphviz image skipped: {type(exc).__name__}; ASCII diagram used instead)")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario", nargs="?", default="all", choices=["all", "structure", *SCENARIOS])
    parser.add_argument("--delay", type=float, default=0.0, help="seconds between ticks (lab spec: 0.5)")
    args = parser.parse_args()
    if args.scenario in ("all", "structure"):
        print_structure()
    for name in SCENARIOS if args.scenario == "all" else [args.scenario] if args.scenario in SCENARIOS else []:
        run_scenario(name, args.delay)
