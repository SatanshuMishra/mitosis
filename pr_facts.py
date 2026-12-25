import json
import os
import re
import subprocess
from collections import Counter

import core
import handoff
import referee
import shape

SENTENCE_END = re.compile(r"[.?!](?= |$)")

NAMEABLE = re.compile(r"[A-Za-z0-9._/-]{1,100}")

UNNAMEABLE_WORDS = ("reverted", "speculative", "unverified")

NAMED_LIMIT = 3

TEST_ROW_LIMIT = 10

CHANGE_LINE_LIMIT = 12

CHANGE_WORD_LIMIT = 300

TESTING_ROW_LIMIT = 12

TESTING_WORD_LIMIT = 250

TITLE_RULE = "#/properties/title"

CONNECTORS = ("and", "or", "the", "a", "an", "of", "to", "with", "for", "in", "on")

TRAILING_PUNCTUATION = ".,;:!?-"

SENTENCE_RULE = "#/$defs/sentence"

CHECK_RULE = "#/$defs/cell"

PROBE_COMMIT = "0" * 40

INSTALL = "install pull-request 0.3.0 or later"

NO_FIELDS_FLAG = 'unknown flag "--fields"'

RECORDED_BOTH_WAYS = "passes with and without the work"

RESULTS = {
    "pass": "passes against the finished work",
    "inert": RECORDED_BOTH_WAYS,
    "inconclusive": "Not run: the acceptance command was inconclusive",
    "not-applicable": "Not run: the gate does not apply to it",
}

UNJUDGED = "Not run: the gate did not judge it"

CLASSED = "Not run: the caller classed it %s, so no run judged it"

NO_ACCEPTANCE = "Not run: the Step names no acceptance test"

GATE_FAILED = {"check": "Acceptance gate", "result": "Not run: the gate could not run"}


class RenderError(RuntimeError):
    pass


def first_sentence(task):
    text = " ".join(str(task or "").split())
    end = SENTENCE_END.search(text)
    return text[: end.end()] if end else text


def _steps(plan, msp):
    by_name = {item.get("name"): item for item in plan.get("items") or []}
    return tuple((name, by_name.get(name) or {}) for name in plan["msps"][msp]["steps"])


def msp_manifest_gaps(plan, msp):
    items = plan.get("items") or []
    owned = set(plan["msps"][msp]["steps"])
    return list(
        dict.fromkeys(
            gap["manifest"]
            for gap in shape.manifest_gaps(items)
            if gap["reached"] == 0
            and 0 <= gap["owner"] < len(items)
            and items[gap["owner"]].get("name") in owned
        )
    )


def conventional_prefix(kind, scope):
    return "%s%s" % (kind, "(%s)" % scope if scope else "")


def _accepted(title):
    return not handoff.errors_at(RENDER_SCHEMA, TITLE_RULE, title)


def _trimmed(words):
    if len(words) <= 1:
        return tuple(words)
    last = words[-1].rstrip(TRAILING_PUNCTUATION)
    if not last or last.lower() in CONNECTORS:
        return _trimmed(words[:-1])
    return tuple(words[:-1]) + (last,)


def _subject_candidates(subject):
    words = subject.split()
    shortened = tuple(" ".join(_trimmed(words[:count])) for count in range(len(words) - 1, 0, -1))
    return (subject,) + shortened


def _refused_patterns(scope, node, refused=False):
    if isinstance(node, list):
        return tuple(found for value in node for found in _refused_patterns(scope, value, refused))
    if not isinstance(node, dict):
        return ()
    own = (node["pattern"],) if refused and isinstance(node.get("pattern"), str) else ()
    behind = (
        _refused_patterns(*handoff.referred(scope, node["$ref"]), refused) if "$ref" in node else ()
    )
    nested = tuple(
        found
        for key, value in node.items()
        if key not in ("pattern", "$ref")
        for found in _refused_patterns(scope, value, refused != (key == "not"))
    )
    return own + behind + nested


def _untagged(header):
    return "%s: %s" % (conventional_prefix(header["type"], header.get("scope")), header["subject"])


def refused_subject(header, parts=1):
    prefix = conventional_prefix(header["type"], header.get("scope"))
    if not _accepted("%s: a a" % prefix):
        return None
    as_titled = _untagged(header) + (" (a)" if parts > 1 else "")
    found = (
        re.search(pattern, as_titled)
        for pattern in _refused_patterns(*handoff.part_at(RENDER_SCHEMA, TITLE_RULE))
    )
    fragments = tuple(match.group(0) for match in found if match) + tuple(
        dict.fromkeys(header["subject"])
    )
    refused = next(
        (fragment for fragment in fragments if not _accepted("%s: a%sa" % (prefix, fragment))), None
    )
    return refused and refused.strip(" ")


def _tagged(header, tag):
    prefix = conventional_prefix(header["type"], header.get("scope"))
    subjects = _subject_candidates(header["subject"])
    return tuple("%s: %s (%s)" % (prefix, subject, tag) for subject in subjects)


def _title(header, plan, msp):
    parts = len(plan.get("msps") or [])
    if parts <= 1 or refused_subject(header, parts) is not None:
        return _untagged(header)
    tags = (plan["msps"][msp]["label"], "part %d of %d" % (msp + 1, parts))
    by_subject = zip(*(_tagged(header, tag) for tag in tags))
    tagged = tuple(title for titles in by_subject for title in titles)
    return next((title for title in tagged if _accepted(title)), tagged[0])


def _problem(header):
    why = list(header.get("why") or ())
    return why if len(why) <= 4 else [" ".join(why)]


def _impact(header):
    impact = list(header.get("impact") or ())
    return impact if impact else [header.get("blast_radius")]


def _folded(passed, total):
    if passed == total:
        return (
            "1 acceptance test passes against the finished work"
            if total == 1
            else "%d acceptance tests pass against the finished work" % total
        )
    return _partly_folded(passed, total)


def _partly_folded(passed, total):
    return (
        "%d of %d acceptance tests pass against the finished work; the rest are not proven"
        % (passed, total)
    )


def _probe_folded(_, total):
    return _partly_folded(total, total)


def _recorded_guard(judged):
    return (
        judged.get("outcome") in ("pass", "not-applicable")
        and judged.get("with_work") == 0
        and judged.get("reverted") == 0
    )


def _result(judged):
    if judged.get("class"):
        return CLASSED % judged["class"]
    if _recorded_guard(judged):
        return RECORDED_BOTH_WAYS
    return RESULTS.get(judged.get("outcome"), UNJUDGED)


def _passed(judged):
    return judged.get("outcome") == "pass" and not judged.get("class")


def _tally(fold, judged):
    return fold(sum(1 for entry in judged if _passed(entry)), len(judged))


def _check_label(label, stand_in):
    return stand_in if handoff.errors_at(FIELDS_SCHEMA, CHECK_RULE, label) else label


def _testing(plan, msp, outcome_of, fold, closing):
    steps = _steps(plan, msp)
    numbered = tuple(enumerate(steps, 1))
    tests = tuple(
        (name, entry) for name, item in steps for entry in item.get("acceptance") or ()
    )
    if len(tests) <= TEST_ROW_LIMIT:
        proven = [
            {
                "check": _check_label(
                    "%s::%s" % (entry.get("file"), entry.get("test")), "Acceptance test %d" % number
                ),
                "result": _result(outcome_of(name, entry)),
            }
            for number, (name, entry) in enumerate(tests, 1)
        ]
    else:
        proven = [
            {
                "check": _check_label(name, "Step %d" % number),
                "result": _tally(fold, [outcome_of(name, entry) for entry in item["acceptance"]]),
            }
            for number, (name, item) in numbered
            if item.get("acceptance")
        ]
    untested = [
        {"check": _check_label(name, "Step %d" % number), "result": NO_ACCEPTANCE}
        for number, (name, item) in numbered
        if not item.get("acceptance")
    ]
    if len(proven) + len(untested) + len(closing) <= TESTING_ROW_LIMIT:
        return proven + untested + list(closing)
    return _folded_rows(tests, len(untested), outcome_of, fold) + list(closing)


def _folded_rows(tests, untested, outcome_of, fold):
    proven = (
        [
            {
                "check": "Acceptance tests",
                "result": _tally(fold, [outcome_of(name, entry) for name, entry in tests]),
            }
        ]
        if tests
        else []
    )
    missing = (
        [
            {
                "check": "Steps with no acceptance test",
                "result": "Not run: %s no acceptance test"
                % _counted(untested, "Step names", "Steps name"),
            }
        ]
        if untested
        else []
    )
    return proven + missing


def _proven_head_row(proven_head, gated):
    return {
        "check": "Proven head",
        "result": "Not run: the caller proved %s after mitosis gated %s"
        % (proven_head[:12], gated[:12]),
    }


def _line_total(entries, key):
    return sum(entry[key] for entry in entries)


def _changed_clause(entries):
    added, removed = _line_total(entries, "added"), _line_total(entries, "removed")
    lines = (
        "%s added" % _counted(added, "line", "lines") if added else "",
        "%s removed" % (removed if added else _counted(removed, "line", "lines")) if removed else "",
    )
    told = " and ".join(part for part in lines if part)
    return "%d changed%s" % (len(entries), ", " + told if told else "")


def _new_clause(entries):
    added = _line_total(entries, "added")
    return "%d new%s" % (len(entries), ", " + _counted(added, "line", "lines") if added else "")


def _removed_clause(entries):
    return "%d removed" % len(entries)


TEST_FILE_CLAUSES = (("changed", _changed_clause), ("new", _new_clause), ("removed", _removed_clause))


def _test_files_rows(file_changes):
    touched = tuple(entry for entry in file_changes if referee.is_test_file(entry["path"]))
    grouped = tuple(
        (clause, tuple(entry for entry in touched if entry["kind"] == kind))
        for kind, clause in TEST_FILE_CLAUSES
    )
    told = "; ".join(clause(entries) for clause, entries in grouped if entries)
    return [{"check": "Test files", "result": told}] if told else []


def _testing_words(rows):
    return sum(len(cell.split()) for row in rows for cell in (row["check"], row["result"]))


def _with_test_files(testing, closing, file_changes):
    last = len(testing) - len(closing)
    told = testing[:last] + _test_files_rows(file_changes) + testing[last:]
    fits = len(told) <= TESTING_ROW_LIMIT and _testing_words(told) <= TESTING_WORD_LIMIT
    return told if fits else testing


def _closing(gate_result, gate_error, proven_head):
    gated = (gate_result or {}).get("commit") or ""
    return ([GATE_FAILED] if gate_error else []) + (
        [_proven_head_row(proven_head, gated)]
        if proven_head is not None and proven_head != gated
        else []
    )


def _outcomes(gate_result):
    judged = {
        (entry.get("step"), entry.get("file"), entry.get("test")): entry
        for entry in (gate_result or {}).get("properties") or []
    }
    return lambda name, entry: judged.get((name, entry.get("file"), entry.get("test"))) or {}


def _nameable(path):
    return (
        isinstance(path, str)
        and NAMEABLE.fullmatch(path) is not None
        and not any(word in path.lower() for word in UNNAMEABLE_WORDS)
    )


def _counted(count, singular, plural):
    return "%d %s" % (count, singular if count == 1 else plural)


def _names(paths):
    named = [path for path in paths if _nameable(path)][:NAMED_LIMIT]
    hidden = len(paths) - len(named)
    if not hidden:
        return named[0] if len(named) == 1 else "%s and %s" % (", ".join(named[:-1]), named[-1])
    return "%s and %d more" % (", ".join(named), hidden)


def _sentence(lead, paths, tail=""):
    if not any(_nameable(path) for path in paths):
        return "%s%s." % (lead, tail)
    return "%s%s: %s." % (lead, tail, _names(paths))


def _paths_of(entries):
    return list(dict.fromkeys(entry.get("path") for entry in entries or ()))


def _overlap_lead(entry):
    others = list(entry.get("also_in") or ())
    order = list(entry.get("integration_order") or ())
    if not others or not all(_nameable(label) for label in others + order):
        return "A file this branch writes is also changed by another MSP"
    return "A file this branch writes is also changed by MSP %s, so merge in the order %s" % (
        ", ".join(others),
        " then ".join(order),
    )


def _overlap_sentences(entries):
    return tuple(_sentence(_overlap_lead(entry), [entry.get("path")]) for entry in entries or ())


def _tradeoffs(plan, msp, findings, exception, foreign):
    found = findings or {}
    undeclared = list(dict.fromkeys(found.get("undeclared") or ()))
    left_out = list(dict.fromkeys(found.get("left_out") or ()))
    unwritten = list(dict.fromkeys(found.get("unwritten") or ()))
    crossing = _paths_of(found.get("crossing"))
    foreign_paths = _paths_of(foreign)
    gaps = msp_manifest_gaps(plan, msp)
    sentences = (
        undeclared
        and _sentence(
            "Reconcile found %s"
            % _counted(len(undeclared), "undeclared write", "undeclared writes"),
            undeclared,
        ),
        left_out
        and _sentence(
            "This branch leaves out %s" % _counted(len(left_out), "new file", "new files"),
            left_out,
            " no reply named",
        ),
        unwritten
        and _sentence(
            "Reconcile found %s"
            % _counted(len(unwritten), "declared path", "declared paths"),
            unwritten,
            " never written",
        ),
        crossing
        and _sentence(
            "Another MSP also changes %s" % _counted(len(crossing), "file", "files"),
            crossing,
            " this branch writes",
        ),
        foreign_paths
        and _sentence(
            "A Lane changed %s" % _counted(len(foreign_paths), "file", "files"),
            foreign_paths,
            " another Lane of this MSP owned and had already committed",
        ),
        gaps
        and _sentence(
            "The build leaves %s"
            % _counted(len(gaps), "package manifest", "package manifests"),
            gaps,
            " exporting nothing",
        ),
        exception is not None
        and "This MSP has %s, so its base is the feature branch."
        % _counted(len(exception.get("producers") or ()), "producer", "producers"),
    ) + _overlap_sentences(found.get("shared_overlaps"))
    return [sentence for sentence in sentences if sentence]


def _meets_format(line):
    return not handoff.errors_at(FIELDS_SCHEMA, SENTENCE_RULE, line)


def _step_line(name, number):
    named = "Build the Step %s." % name
    return named if _nameable(name) and _meets_format(named) else "Build Step %d." % number


def _lines_by_step(steps):
    lines = [_step_line(name, number) for number, (name, _) in enumerate(steps, 1)]
    if len(lines) <= CHANGE_LINE_LIMIT:
        return lines
    kept = CHANGE_LINE_LIMIT - 1
    return lines[:kept] + ["Build %d more Steps." % (len(lines) - kept)]


def _change(steps):
    openings = [first_sentence(item.get("task")) for _, item in steps]
    times = Counter(opening.casefold() for opening in openings)
    lines = [
        opening
        if times[opening.casefold()] == 1 and _meets_format(opening)
        else _step_line(name, number)
        for number, ((name, _), opening) in enumerate(zip(steps, openings), 1)
    ]
    fits = (
        len(lines) <= CHANGE_LINE_LIMIT
        and sum(len(line.split()) for line in lines) <= CHANGE_WORD_LIMIT
    )
    return lines if fits else _lines_by_step(steps)


def _base(header, plan, msp):
    return {
        "title": _title(header, plan, msp),
        "problem": _problem(header),
        "change": _change(_steps(plan, msp)),
        "impact": _impact(header),
    }


def facts(
    header,
    plan,
    msp,
    gate_result=None,
    gate_error=None,
    findings=None,
    exception=None,
    foreign=(),
    proven_head=None,
    file_changes=(),
):
    closing = _closing(gate_result, gate_error, proven_head)
    testing = _with_test_files(
        _testing(plan, msp, _outcomes(gate_result), _folded, closing), closing, file_changes
    )
    tradeoffs = _tradeoffs(plan, msp, findings, exception, foreign)
    return {
        **_base(header, plan, msp),
        "testing": testing,
        **({"tradeoffs": tradeoffs} if tradeoffs else {}),
    }


def probe_facts(header, plan, msp):
    closing = [GATE_FAILED, _proven_head_row(PROBE_COMMIT, PROBE_COMMIT)]
    return {
        **_base(header, plan, msp),
        "testing": _testing(plan, msp, lambda name, entry: {"outcome": "pass"}, _probe_folded, closing),
    }


def _refusal(command, path, completed):
    lines = [line.strip() for line in (completed.stderr or "").splitlines() if line.strip()]
    if any(NO_FIELDS_FLAG in line for line in lines):
        return (
            "the pull-request command %s is older than 0.3.0 and its render has no --fields; %s"
            % (command, INSTALL)
        )
    return "pull-request render exited %d on the facts file %s%s" % (
        completed.returncode,
        path,
        ": " + "; ".join(lines) if lines else "",
    )


RENDER = "pull-request render"

RENDER_REPLY = "the reply of pull-request render"

RENDER_SCHEMA = "h16-pr-render"

FIELDS_SCHEMA = "h15-pr-fields"


def _printed(stdout):
    text = (stdout or "").strip()
    try:
        value = json.loads(text)
    except ValueError as error:
        raise RenderError(
            "%s printed no title and body: %s, written by %s, is not one JSON value for the owned schema %s (%s)"
            % (RENDER, RENDER_REPLY, RENDER, handoff.file_name(RENDER_SCHEMA), error)
        )
    try:
        reply = handoff.require(RENDER_SCHEMA, value, RENDER_REPLY, RENDER)
    except handoff.HandoffError as error:
        raise RenderError(str(error))
    return reply["title"], reply["body"]


def render(command, facts, path, env=None):
    try:
        handoff.require(FIELDS_SCHEMA, facts, path, "mitosis")
    except handoff.HandoffError as error:
        raise RenderError(str(error))
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(facts, ensure_ascii=False) + "\n")
    try:
        completed = subprocess.run(
            [command, "render", "--fields", path],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            env=env,
        )
    except OSError as error:
        raise RenderError(
            "the pull-request command %s could not run (%s); %s" % (command, error.strerror, INSTALL)
        )
    if completed.returncode != 0:
        raise RenderError(_refusal(command, path, completed))
    return _printed(completed.stdout)
