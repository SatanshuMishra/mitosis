import datetime
import fcntl
import glob
import json
import os
import re
import sys

import core
import metrics_writer
import run
import spend

PLUGIN = "mitosis"

CATALOGUE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalogue.json")

UNSAFE_CHARACTER = re.compile(r"[^a-z0-9.-]")

LEADING_UNSAFE = re.compile(r"^[^a-z0-9]+")

FALLBACK_NAME = "run"

STAMP_LENGTH = len(".YYYYMMDDTHHMMSSZ")

NAME_LIMIT = metrics_writer.NAME_LIMIT - STAMP_LENGTH

PARTITION_SEPARATOR = "="

SPEND_KEYS = ("usd", "tokens", "spend", "prices_date", "unpriced_models", "sessions_missing")

RECONCILE_KEYS = ("undeclared", "unwritten", "crossing", "fatal")

LANE_INTERRUPTED = "interrupted"

RECORDED_LANE_STATES = core.LANE_STATES + (LANE_INTERRUPTED,)

STOP_EXIT = "exit"

STOP_SIGNAL = "signal"

STOP_ABANDONED = "abandoned"

LOCK_SUFFIX = ".metrics.lock"

START_KEYS = ("mode", "input", "concurrency", "run_dir", "tier_models")

PLAN_KEYS = ("plan_id", "steps", "lanes", "msps", "clusters", "lane_width")

LANE_START_KEYS = ("lane", "msp", "tier", "model", "session_id")


def plan_clusters(plan):
    items = plan.get("items") or []
    index_of = {item.get("name"): index for index, item in enumerate(items)}
    lanes = tuple(tuple(index_of[name] for name in lane.get("steps") or ()) for lane in plan.get("lanes") or ())
    return core.clusters(items, lanes, plan.get("shared_files") or ())


def field_name(value):
    return str(value).replace("-", "_")


def zero_counts(values):
    return {field_name(value): 0 for value in values}


def counted(values, keys):
    names = tuple(field_name(value) for value in values if value in keys)
    return {**zero_counts(keys), **{name: names.count(name) for name in set(names)}}


def mode_of(args):
    if args.plan_only:
        return "plan-only"
    if args.resume:
        return "resume" if args.no_push else "ship"
    return "build"


def run_name(run_dir):
    folder = os.path.basename(os.path.normpath(run_dir)).lower()
    cleaned = LEADING_UNSAFE.sub("", UNSAFE_CHARACTER.sub("-", folder))
    return cleaned[:NAME_LIMIT] or FALLBACK_NAME


def numbered_name(name, number):
    if number == 1:
        return name
    suffix = "-%d" % number
    return name[: NAME_LIMIT - len(suffix)] + suffix


def taken(root, repo, candidate):
    return os.path.lexists(
        metrics_writer.event_path(root, PLUGIN, repo, candidate)
    ) or os.path.lexists(metrics_writer.summary_path(root, PLUGIN, repo, candidate))


def free_run_id(root, repo, name, start):
    number = 1
    while taken(root, repo, metrics_writer.run_id(numbered_name(name, number), start)):
        number = number + 1
    return metrics_writer.run_id(numbered_name(name, number), start)


def moment(text):
    return datetime.datetime.fromisoformat(text)


def warn(text):
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


def warn_failure(what, error):
    warn(metrics_writer.WARNING_PREFIX + what + ": " + (str(error) or type(error).__name__))


def tier_model_records(models):
    return [{"tier": tier, "model": models[tier]} for tier in core.TIERS if tier in (models or {})]


def partition(folder):
    return os.path.basename(folder).partition(PARTITION_SEPARATOR)[2]


def read_lines(path):
    with open(path, encoding="utf-8") as handle:
        return tuple(json.loads(line) for line in handle if line.strip())


def store_files(root, kind, suffix):
    pattern = os.path.join(glob.escape(root), "plugin=*", "kind=" + kind, "repo=*", "*" + suffix)
    return sorted(glob.glob(pattern))


def run_of(path, suffix):
    repo_folder = os.path.dirname(path)
    plugin_folder = os.path.dirname(os.path.dirname(repo_folder))
    return partition(plugin_folder), partition(repo_folder), os.path.basename(path)[: -len(suffix)]


def child_records(root, parent, kind, suffix):
    found = ()
    for path in store_files(root, kind, suffix):
        try:
            lines = read_lines(path)
        except (OSError, ValueError) as error:
            warn_failure("reading child " + kind + " " + path, error)
            continue
        if not lines or lines[0].get("parent") != parent:
            continue
        plugin, repo, name = run_of(path, suffix)
        found = found + (({"plugin": plugin, "repo": repo, "run": name}, lines),)
    return found


def child_event_runs(root, parent):
    return tuple(
        {**place, "session": lines[0].get("session"), "start": lines[0].get("ts"), "end": lines[-1].get("ts")}
        for place, lines in child_records(root, parent, "event", metrics_writer.EVENT_SUFFIX)
    )


def child_summary_runs(root, parent):
    return tuple(
        {**place, "usd": lines[0].get("usd")}
        for place, lines in child_records(root, parent, "summary", metrics_writer.SUMMARY_SUFFIX)
    )


def children_of(root, parent):
    events = child_event_runs(root, parent)
    summaries = {(entry["plugin"], entry["repo"], entry["run"]): entry for entry in child_summary_runs(root, parent)}
    keys = tuple(dict.fromkeys(
        tuple((entry["plugin"], entry["repo"], entry["run"]) for entry in events) + tuple(summaries)
    ))
    listed = [
        {
            "plugin": key[0],
            "run": key[2],
            "usd": summaries[key]["usd"] if key in summaries else None,
            "missing": key not in summaries,
        }
        for key in keys
    ]
    spans = [
        {"session": entry["session"], "start": entry["start"], "end": entry["end"]}
        for entry in events
        if entry["session"] is not None
    ]
    return listed, spans


def unknown_spend():
    return {
        "usd": None,
        "tokens": None,
        "spend": [],
        "prices_date": None,
        "unpriced_models": [],
        "sessions_missing": None,
    }


def reconcile_counts(findings):
    found = findings if isinstance(findings, dict) else {}
    return {
        "undeclared": len(found.get("undeclared") or ()),
        "unwritten": len(found.get("unwritten") or ()),
        "crossing": len(found.get("crossing") or ()),
        "fatal": 1 if found.get("fatal") else 0,
    }


def lane_seconds(record):
    seconds = run.seconds_between(record.get("started"), record.get("finished"))
    return seconds if seconds is not None else 0


class Run:
    def __init__(self, identity, parallelism, lock=None):
        self.identity = identity
        self.parallelism = parallelism
        self.lock = lock
        self.seen = {
            "plan": None,
            "steps": None,
            "calls": (),
            "dispatched": {},
            "settled": {},
            "lane_ended": frozenset(),
            "ending": False,
            "gated": (),
            "reconciled": {},
            "finished": {},
        }

    @property
    def env(self):
        return None if self.identity is None else self.identity["env"]

    def guarded(self, what, action):
        if self.identity is None:
            return
        try:
            action()
        except Exception as error:
            warn_failure(what, error)

    def remember(self, **changes):
        self.seen = {**self.seen, **changes}

    def append(self, event, fields):
        identity = self.identity
        warning = metrics_writer.append_event(
            PLUGIN,
            core.__version__,
            identity["repo"],
            identity["run"],
            event,
            fields,
            now=moment(run.now()),
        )
        if warning is not None:
            warn(warning)

    def label(self, msp):
        plan = self.seen["plan"]
        return run._label(plan["plan"], msp) if plan is not None else str(msp)

    def model_of(self, tier):
        return (self.identity["models"] or {}).get(tier)

    def tier_of(self, lane):
        plan = self.seen["plan"]
        lanes = (plan["plan"].get("lanes") or []) if plan is not None else []
        return lanes[lane].get("tier") if 0 <= lane < len(lanes) else None

    def started(self):
        identity = self.identity
        self.append(
            "run.start",
            {
                "mode": identity["mode"],
                "input": identity["input"],
                "concurrency": identity["concurrency"],
                "plan_id": None,
                "run_dir": identity["run_dir"],
                "tier_models": tier_model_records(identity["models"]),
            },
        )

    def stage_ended(self, stage, began, session_ids):
        def record():
            calls = tuple((stage, session) for session in session_ids)
            self.remember(calls=self.seen["calls"] + calls)
            self.append(
                "stage.end",
                {
                    "stage": stage,
                    "seconds": run.seconds_between(began, run.now()),
                    "calls": len(calls),
                },
            )

        self.guarded("the " + stage + " stage", record)

    def structured(self, items):
        steps = len(items) if isinstance(items, list) else None
        self.guarded("the Step count", lambda: self.remember(steps=steps))

    def planned(self, plan, width, fatal):
        def record():
            figures = {
                "plan": plan,
                "plan_id": plan.get("plan_id"),
                "steps": len(plan.get("items") or []),
                "lanes": len(plan.get("lanes") or []),
                "msps": len(plan.get("msps") or []),
                "clusters": len(plan_clusters(plan)),
                "lane_width": width,
            }
            self.remember(plan=figures)
            self.append(
                "plan",
                {
                    **{key: value for key, value in figures.items() if key != "plan"},
                    "fatal": fatal,
                },
            )

        self.guarded("the plan", record)

    def observe(self, boundary, record):
        handlers = {
            "lane-dispatched": self.lane_dispatched,
            "step-dispatched": self.step_dispatched,
            "lane-settled": self.lane_settled,
            "dispatch-ended": self.dispatch_ended,
            "gated": self.gated,
            "reconciled": self.reconciled,
            "msp-finished": self.msp_finished,
        }
        handler = handlers.get(boundary)
        if handler is not None:
            self.guarded("the " + boundary + " boundary", lambda: handler(record))

    def lane_fields(self, lane, msp, tier, session_id):
        return {
            "lane": lane,
            "msp": self.label(msp),
            "tier": tier,
            "model": self.model_of(tier),
            "session_id": session_id,
        }

    def lane_dispatched(self, record):
        lane = record["lane"]
        fields = self.lane_fields(lane, record["msp"], record.get("tier"), record.get("session_id"))
        self.remember(
            dispatched={**self.seen["dispatched"], lane: fields},
            calls=self.seen["calls"] + (("worker", record.get("session_id")),),
        )
        self.append("lane.start", fields)

    def step_dispatched(self, record):
        call = ("worker", record.get("session_id"))
        if call not in self.seen["calls"]:
            self.remember(calls=(*self.seen["calls"], call))

    def lane_end_fields(self, lane, record, **ending):
        return {
            **self.lane_fields(lane, record.get("msp"), self.tier_of(lane), record.get("session_id")),
            "state": record.get("state"),
            **ending,
            "seconds": lane_seconds(record),
        }

    def counted_lane(self, lane, record):
        return lane in self.seen["dispatched"] or record.get("started") is None

    def lane_settled(self, record):
        lane = int(record["lane"])
        entry = record.get("record") or {}
        if self.counted_lane(lane, entry):
            self.remember(settled={**self.seen["settled"], lane: entry})

    def interrupted_lanes(self):
        return tuple(lane for lane in sorted(self.seen["dispatched"]) if lane not in self.seen["settled"])

    def interrupted_run(self, lane):
        return {**self.seen["dispatched"][lane], "state": LANE_INTERRUPTED, "seconds": None}

    def lane_runs(self):
        return [
            self.lane_end_fields(lane, record)
            for lane, record in sorted(self.seen["settled"].items())
            if record.get("started") is not None
        ] + [self.interrupted_run(lane) for lane in self.interrupted_lanes()]

    def lane_ended(self, lane, fields):
        self.remember(lane_ended=self.seen["lane_ended"] | {lane})
        self.append("lane.end", fields)

    def closing_fields(self, lane):
        record = self.seen["settled"].get(lane)
        if record is None:
            return {**self.seen["dispatched"][lane], "state": LANE_INTERRUPTED, "exit": None, "seconds": None}
        return {
            **self.seen["dispatched"][lane],
            "state": record.get("state"),
            "exit": record.get("exit"),
            "seconds": lane_seconds(record),
        }

    def open_lanes_ended(self):
        for lane in sorted(self.seen["dispatched"]):
            if lane not in self.seen["lane_ended"]:
                self.lane_ended(lane, self.closing_fields(lane))

    def dispatch_ended(self, record):
        if self.seen["ending"]:
            return
        dispatched = self.seen["dispatched"]
        settled = {
            int(lane): entry
            for lane, entry in (record.get("lanes") or {}).items()
            if self.counted_lane(int(lane), entry)
        }
        self.remember(settled={**self.seen["settled"], **settled})
        for lane, entry in sorted(settled.items()):
            if lane not in dispatched or lane in self.seen["lane_ended"]:
                continue
            self.lane_ended(lane, self.lane_end_fields(lane, entry, exit=entry.get("exit")))
        self.write_summary(None, None, {"stop": None, "signal": None, "partial": True})

    def gated(self, record):
        msp = record["msp"]
        outcome = (record.get("gate") or {}).get("outcome")
        fields = {
            "msp": self.label(msp),
            "outcome": outcome,
            "reused": bool(record.get("reused")),
            "seconds": record.get("seconds"),
        }
        self.remember(gated=self.seen["gated"] + ({**fields, "msp": msp},))
        self.append("gate", fields)

    def reconciled(self, record):
        msp = record["msp"]
        counts = reconcile_counts(record.get("findings"))
        self.remember(reconciled={**self.seen["reconciled"], msp: counts})
        self.append("reconcile", {"msp": self.label(msp), **counts})

    def msp_finished(self, record):
        msp = record["msp"]
        finished = record.get("record") or {}
        fields = {"msp": self.label(msp), "state": finished.get("state")}
        stacked = bool((finished.get("ship") or {}).get("stacking_exception"))
        self.remember(finished={**self.seen["finished"], msp: {**fields, "stacked": stacked}})
        self.append("msp.end", fields)

    def foreign_writes(self):
        entries = [
            {**entry, "lane": lane}
            for lane, record in self.seen["settled"].items()
            for entry in record.get("foreign_writes") or ()
        ]
        return len(run.unique_foreign(entries))

    def outcomes_of(self, msp):
        return tuple(entry["outcome"] for entry in self.seen["gated"] if entry["msp"] == msp)

    def msp_runs(self):
        return [
            {
                "msp": finished["msp"],
                "state": finished["state"],
                "gate": (self.outcomes_of(msp) or (None,))[-1],
                "gates": list(self.outcomes_of(msp)),
                "reconcile_clean": None
                if msp not in self.seen["reconciled"]
                else not any(self.seen["reconciled"][msp].values()),
            }
            for msp, finished in sorted(self.seen["finished"].items())
        ]

    def own_spend(self, start, end, spans):
        try:
            found = spend.as_dict(
                spend.run_spend(
                    os.environ.get("HOME") or os.path.expanduser("~"),
                    [{"source": source, "session": session} for source, session in self.seen["calls"]],
                    os.environ.get(metrics_writer.SESSION_VARIABLE) or None,
                    (spend.instant(start), spend.instant(end)),
                    spans,
                    spend.load_prices(),
                )
            )
        except Exception as error:
            warn_failure("reading spend", error)
            return unknown_spend()
        return {key: found[key] for key in SPEND_KEYS}

    def summary_fields(self, code, meaning, end, stop, spent=None):
        identity = self.identity
        plan = self.seen["plan"]
        runs = self.lane_runs()
        settled = self.seen["settled"]
        gated = self.seen["gated"]
        try:
            listed, spans = children_of(identity["root"], identity["parent"])
        except Exception as error:
            warn_failure("scanning the store for child runs", error)
            listed, spans = [], []
        spent = self.own_spend(identity["start"], end, spans) if spent is None else spent
        return {
            "mode": identity["mode"],
            "input": identity["input"],
            "exit": code,
            "meaning": meaning,
            **stop,
            "plan_id": plan["plan_id"] if plan is not None else None,
            "run_dir": identity["run_dir"],
            "steps": plan["steps"] if plan is not None else self.seen["steps"],
            "lanes": plan["lanes"] if plan is not None else None,
            "msps": plan["msps"] if plan is not None else None,
            "clusters": plan["clusters"] if plan is not None else None,
            "lane_width": plan["lane_width"] if plan is not None else None,
            "peak_parallel": self.parallelism(
                {str(lane): record for lane, record in settled.items() if record.get("started")}
            )[0],
            "concurrency": identity["concurrency"],
            "lane_states": counted(
                tuple(record.get("state") for record in settled.values())
                + (LANE_INTERRUPTED,) * len(self.interrupted_lanes()),
                RECORDED_LANE_STATES,
            ),
            "lane_seconds": sum(entry["seconds"] for entry in runs if entry["seconds"] is not None),
            "wall_seconds": run.seconds_between(identity["start"], end),
            "msp_states": counted(
                tuple(entry["state"] for entry in self.seen["finished"].values()), core.MSP_STATES
            ),
            "gates": counted(tuple(entry["outcome"] for entry in gated), core.GATE_OUTCOMES),
            "gates_reused": sum(1 for entry in gated if entry["reused"]),
            "reconcile": {
                key: sum(counts[key] for counts in self.seen["reconciled"].values())
                for key in RECONCILE_KEYS
            },
            "foreign_writes": self.foreign_writes(),
            "stacking_exceptions": sum(
                1 for entry in self.seen["finished"].values() if entry["stacked"]
            ),
            "tier_models": tier_model_records(identity["models"]),
            "lane_runs": runs,
            "msp_runs": self.msp_runs(),
            **spent,
            "spend_complete": spent["sessions_missing"] == 0 and not spent["unpriced_models"],
            "children": listed,
            "spend_scope": "own",
        }

    def write_summary(self, code, meaning, stop, spent=None):
        identity = self.identity
        end = run.now()
        warning = metrics_writer.write_summary(
            PLUGIN,
            core.__version__,
            identity["repo"],
            identity["run"],
            self.summary_fields(code, meaning, end, stop, spent),
            now=moment(end),
        )
        if warning is not None:
            warn(warning)

    def began_ending(self):
        if self.identity is None or self.seen["ending"]:
            return False
        self.remember(ending=True)
        return True

    def finished(self, code, meaning, stop, spent=None):
        self.guarded("the open Lanes' ends", self.open_lanes_ended)
        self.guarded(
            "the run's summary",
            lambda: self.write_summary(code, meaning, {**stop, "partial": stop["stop"] != STOP_EXIT}, spent),
        )
        self.guarded("the run's end", lambda: self.append("run.end", {"exit": code, "meaning": meaning, **stop}))
        self.guarded("the run lock", self.released_lock)

    def released_lock(self):
        if self.lock is not None:
            released(lock_path(self.identity["run_dir"], self.identity["run"]), self.lock)

    def ended(self, code, meaning):
        if self.began_ending():
            self.finished(code, meaning, {"stop": STOP_EXIT, "signal": None})

    def interrupted(self, signal_name):
        if self.began_ending():
            self.finished(
                None,
                None,
                {"stop": STOP_SIGNAL, "signal": signal_name},
                unknown_spend(),
            )


UNRECORDED = Run(None, None)


def write_catalogue():
    try:
        with open(CATALOGUE_PATH, encoding="utf-8") as handle:
            catalogue = json.load(handle)
    except (OSError, ValueError) as error:
        warn_failure("loading " + CATALOGUE_PATH, error)
        return
    warning = metrics_writer.write_catalogue(PLUGIN, catalogue)
    if warning is not None:
        warn(warning)


def identity_for(args, repo, cwd, run_dir, models):
    start = run.now()
    root = metrics_writer.store_root(os.environ)
    repo_name = run.repository_name(repo or cwd)
    run_id = free_run_id(root, repo_name, run_name(run_dir), moment(start))
    return {
        "root": root,
        "repo": repo_name,
        "run": run_id,
        "parent": PLUGIN + "/" + run_id,
        "start": start,
        "mode": mode_of(args),
        "input": "items" if args.items else "spec",
        "concurrency": args.concurrency,
        "run_dir": run_dir,
        "models": dict(models or {}),
        "env": {**os.environ, metrics_writer.PARENT_VARIABLE: PLUGIN + "/" + run_id},
    }


def lock_path(run_dir, run_id):
    return os.path.join(run_dir, run_id + LOCK_SUFFIX)


def released(path, handle):
    try:
        os.remove(path)
    finally:
        handle.close()


def held_lock(path, flags):
    handle = os.fdopen(os.open(path, flags, 0o600), "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BaseException:
        handle.close()
        raise
    return handle


def run_lock(identity):
    try:
        os.makedirs(identity["run_dir"], exist_ok=True)
        return held_lock(lock_path(identity["run_dir"], identity["run"]), os.O_WRONLY | os.O_CREAT)
    except OSError as error:
        warn_failure("locking the run", error)
        return None


def summary_keys():
    with open(CATALOGUE_PATH, encoding="utf-8") as handle:
        return tuple(json.load(handle)["summary"]["fields"])


def envelope_free(line):
    return {key: value for key, value in line.items() if key not in metrics_writer.ENVELOPE}


def existing_summary(root, repo, run_id):
    path = metrics_writer.summary_path(root, PLUGIN, repo, run_id)
    if not os.path.isfile(path):
        return None
    return envelope_free(read_lines(path)[0])


def abandoned_summary(root, repo, run_id, lines):
    stopped = {"exit": None, "meaning": None, "stop": STOP_ABANDONED, "signal": None, "partial": True}
    kept = existing_summary(root, repo, run_id)
    if kept is not None:
        return {**kept, **stopped}
    start = lines[0]
    plans = [line for line in lines if line.get("event") == "plan"]
    plan = plans[-1] if plans else {}
    return {
        **dict.fromkeys(summary_keys()),
        **{key: start.get(key) for key in START_KEYS},
        **{key: plan.get(key) for key in PLAN_KEYS},
        **stopped,
        "spend_complete": False,
    }


def unended_lanes(lines):
    ended = {line.get("lane") for line in lines if line.get("event") == "lane.end"}
    latest_start = {line.get("lane"): line for line in lines if line.get("event") == "lane.start"}
    return tuple(line for lane, line in latest_start.items() if lane not in ended)


def has_run_end(lines):
    return any(line.get("event") == "run.end" for line in lines)


def abandoned_close(root, repo, run_id, path):
    lines = read_lines(path)
    start = lines[0]
    environ = {
        **os.environ,
        metrics_writer.PARENT_VARIABLE: start.get("parent") or "",
        metrics_writer.SESSION_VARIABLE: start.get("session") or "",
    }
    now = datetime.datetime.strptime(lines[-1]["ts"], metrics_writer.TIMESTAMP_FORMAT)
    warnings = tuple(
        metrics_writer.append_event(
            PLUGIN,
            core.__version__,
            repo,
            run_id,
            "lane.end",
            {
                **{key: line.get(key) for key in LANE_START_KEYS},
                "state": LANE_INTERRUPTED,
                "exit": None,
                "seconds": None,
            },
            environ=environ,
            now=now,
        )
        for line in unended_lanes(lines)
    ) + (
        metrics_writer.write_summary(
            PLUGIN, core.__version__, repo, run_id, abandoned_summary(root, repo, run_id, lines), environ=environ, now=now
        ),
        metrics_writer.append_event(
            PLUGIN,
            core.__version__,
            repo,
            run_id,
            "run.end",
            {"exit": None, "meaning": None, "stop": STOP_ABANDONED, "signal": None},
            environ=environ,
            now=now,
        ),
    )
    for warning in warnings:
        if warning is not None:
            warn(warning)


def abandoned_candidate(path):
    lines = read_lines(path)
    if not lines or lines[0].get("event") != "run.start" or has_run_end(lines):
        return None
    run_dir = lines[0].get("run_dir")
    return run_dir if isinstance(run_dir, str) and run_dir else None


def closed_if_abandoned(root, repo, path):
    run_dir = abandoned_candidate(path)
    if run_dir is None:
        return
    run_id = os.path.basename(path)[: -len(metrics_writer.EVENT_SUFFIX)]
    lock = lock_path(run_dir, run_id)
    try:
        handle = held_lock(lock, os.O_WRONLY)
    except (FileNotFoundError, BlockingIOError):
        return
    try:
        if not has_run_end(read_lines(path)):
            abandoned_close(root, repo, run_id, path)
    finally:
        released(lock, handle)


def abandoned_runs_closed(identity):
    folder = os.path.dirname(metrics_writer.event_path(identity["root"], PLUGIN, identity["repo"], identity["run"]))
    pattern = os.path.join(glob.escape(folder), "*" + metrics_writer.EVENT_SUFFIX)
    own = metrics_writer.event_path(identity["root"], PLUGIN, identity["repo"], identity["run"])
    for path in sorted(glob.glob(pattern)):
        if path == own:
            continue
        try:
            closed_if_abandoned(identity["root"], identity["repo"], path)
        except Exception as error:
            warn_failure("closing the abandoned run " + os.path.basename(path), error)


def opened(args, repo, cwd, run_dir, models, parallelism):
    try:
        identity = identity_for(args, repo, cwd, run_dir, models)
    except Exception as error:
        warn_failure("opening the run", error)
        return UNRECORDED
    recorder = Run(identity, parallelism, run_lock(identity))
    recorder.guarded("the abandoned runs", lambda: abandoned_runs_closed(identity))
    recorder.guarded("the catalogue", write_catalogue)
    recorder.guarded("the run's start", recorder.started)
    return recorder
