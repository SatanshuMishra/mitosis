import core

SCALAR_KEYS = (
    "steps",
    "lanes",
    "msps",
    "largest_lane",
    "msps_per_step",
    "parallelism",
    "fused_without_overlap",
    "lane_cycles",
)


def _write_set(item):
    return frozenset(core._files(item))


def _depths(nodes, producers_of):
    depth = {}

    def resolve(node, resolving):
        if node in depth:
            return depth[node]
        if node in resolving:
            return 0
        producers = tuple(producers_of(node))
        below = resolving | frozenset((node,))
        value = 1 + max(resolve(p, below) for p in producers) if producers else 0
        depth[node] = value
        return value

    for node in nodes:
        resolve(node, frozenset())
    return {node: depth[node] for node in nodes}


def _widest_layer(depths):
    layers = {}
    for level in depths.values():
        layers[level] = layers.get(level, 0) + 1
    return max(layers.values()) if layers else 0


def _lane_pairs(lane):
    return tuple((lane[a], lane[b]) for a in range(len(lane)) for b in range(a + 1, len(lane)))


def _fused_pairs(items, lanes):
    return tuple(
        (a, b)
        for lane in lanes
        for a, b in _lane_pairs(lane)
        if not (_write_set(items[a]) & _write_set(items[b]))
    )


def scalars(items, shared_files=()):
    shared = tuple(shared_files or ())
    msps = core.msp_items(items, shared)
    lanes = core.lane_items(items, shared)
    edges = core.lane_after(items, lanes)
    depths = _depths(range(len(lanes)), lambda lane: edges.get(lane, ()))
    steps = len(items)
    return {
        "steps": steps,
        "lanes": len(lanes),
        "msps": len(msps),
        "largest_lane": max((len(lane) for lane in lanes), default=0),
        "msps_per_step": len(msps) / steps if steps else 0.0,
        "parallelism": _widest_layer(depths),
        "fused_without_overlap": len(_fused_pairs(items, lanes)),
        "lane_cycles": sum(
            len(group) for group in core.lane_cycles(items, core.uncontracted_lanes(items, shared))
        ),
    }


FINDING_KINDS = (
    "shared-directory-manifest",
    "group-is-a-chain",
    "fused-without-overlap",
)

FUSED_SHOWN = 8


def _name(items, index):
    name = items[index].get("name")
    return name if isinstance(name, str) and name else "item #%d" % index


def _group(item):
    value = item.get("contract_group")
    if value is None or value == "":
        return None
    return str(value)


def _groups(items):
    groups = {}
    for index, item in enumerate(items):
        group = _group(item)
        if group is not None:
            groups[group] = groups.get(group, ()) + (index,)
    return groups


def _producers(items, index, by_name):
    return tuple(
        by_name[name]
        for name in core._after(items[index])
        if name in by_name and by_name[name] != index
    )


def _producers_within(items, members, by_name):
    member_set = frozenset(members)
    return {
        member: tuple(p for p in _producers(items, member, by_name) if p in member_set)
        for member in members
    }


def _longest_chain(items, members, producers):
    depths = _depths(members, lambda member: producers[member])
    deepest = max(members, key=lambda member: (depths[member], -member))
    chain = (deepest,)
    while producers[chain[0]]:
        candidates = producers[chain[0]]
        step_back = max(candidates, key=lambda member: (depths[member], -member))
        if step_back in chain or depths[step_back] >= depths[chain[0]]:
            break
        chain = (step_back,) + chain
    return chain, depths[deepest]


def _chain_findings(items, groups, by_name):
    found = []
    for group, members in groups.items():
        producers = _producers_within(items, members, by_name)
        chain, depth = _longest_chain(items, members, producers)
        if depth >= 2:
            found.append(
                {
                    "kind": "group-is-a-chain",
                    "detail": "contract_group '%s' contains the after chain %s, which is depth %d"
                    % (group, " -> ".join(_name(items, i) for i in chain), depth),
                }
            )
    return found


JOIN_KINDS = ("shared files", "a chain of after edges", "an interface no contract Step pins")


def _path_kinds(pairs, members, a, b):
    links = tuple(
        (x, y, kind)
        for kind, found in zip(JOIN_KINDS, pairs)
        for x, y in found
        if x in members and y in members
    )
    trail = {a: ()}
    frontier = (a,)
    while frontier and b not in trail:
        reached = {}
        for node in frontier:
            for x, y, kind in links:
                for here, there in ((x, y), (y, x)):
                    if here == node and there not in trail and there not in reached:
                        reached = {**reached, there: trail[node] + (kind,)}
        trail = {**trail, **reached}
        frontier = tuple(reached)
    kinds = trail.get(b, ())
    return [kind for kind in JOIN_KINDS if kind in kinds]


def _listed(parts):
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _joined_by(items, a, b, by_name, pairs, uncontracted, pinned):
    lane = next((lane for lane in uncontracted if a in lane and b in lane), None)
    if lane is None:
        return "joined only because a cycle forced their Lanes to be merged"
    _, chained, _ = pairs
    if (a, b) in chained or (b, a) in chained:
        return "joined by a chain of after edges"
    group = items[a].get("contract_group")
    if (
        group not in (None, "")
        and group == items[b].get("contract_group")
        and str(group) not in pinned
    ):
        return "joined as two halves of one interface that no contract Step pins"
    if a in _producers(items, b, by_name) or b in _producers(items, a, by_name):
        return "joined by an after edge through a Step they both touch"
    kinds = _path_kinds(pairs, frozenset(lane), a, b)
    if kinds == [JOIN_KINDS[0]]:
        return "joined by a run of shared files through other Steps in the Lane"
    return "joined through other Steps in the Lane by " + _listed(kinds)


def _fused_findings(items, lanes, by_name, shared_files=()):
    fused = _fused_pairs(items, lanes)
    if not fused:
        return []
    pairs = core.lane_pairs(items, shared_files)
    uncontracted = core.uncontracted_lanes(items, shared_files)
    pinned = core.pinned_groups(items)
    return [
        {
            "kind": "fused-without-overlap",
            "detail": "%s and %s share a Lane with no file in common, %s"
            % (
                _name(items, a),
                _name(items, b),
                _joined_by(items, a, b, by_name, pairs, uncontracted, pinned),
            ),
        }
        for a, b in fused
    ]


FUSED_LANE = "Lane %d builds the planned parts %s together, joined by %s"


def _part(items, index):
    tag = items[index].get("msp")
    return _name(items, index) if tag in (None, "") else str(tag)


def _steps_named(items, members):
    return "(Steps %s)" % _listed(tuple(_name(items, index) for index in members))


def _file_joins(items, members, shared_files):
    joint = core.joint_tests(items, shared_files)
    holders = {}
    for index in members:
        for path in dict.fromkeys(core._files(items[index])):
            if path not in joint:
                holders[path] = holders.get(path, ()) + (index,)
    return {path: held for path, held in holders.items() if len(held) > 1}


def _joins_parts(items, members):
    return len(frozenset(_part(items, index) for index in members)) > 1


def _file_words(items, files):
    shared = {path: held for path, held in files.items() if _joins_parts(items, held)}
    if not shared:
        return ()
    named = _listed(tuple("%s %s" % (path, _steps_named(items, held)) for path, held in shared.items()))
    return ("the shared file%s %s" % ("" if len(shared) == 1 else "s", named),)


def _chain_words(items, chained):
    return tuple(
        "the after chain from Step %s to Step %s" % (_name(items, a), _name(items, b))
        for a, b in chained
        if _joins_parts(items, (a, b))
    )


def _interface_words(items, interfaced):
    groups = {}
    for pair in interfaced:
        name = _group(items[pair[0]])
        groups[name] = groups.get(name, ()) + pair
    return tuple(
        "contract_group %s, which no contract Step pins %s"
        % (name, _steps_named(items, tuple(sorted(frozenset(members)))))
        for name, members in groups.items()
        if _joins_parts(items, members)
    )


def _waiting_words(items, members, links):
    places = {index: place for place, index in enumerate(members)}
    apart = core.union_find(len(members), tuple((places[a], places[b]) for a, b in links))
    if len(apart) < 2:
        return ()
    tags = tuple(
        frozenset(str(items[members[place]]["msp"]) for place in group if items[members[place]].get("msp"))
        for group in apart
    )
    held = sorted(tag for tag in frozenset().union(*tags) if sum(tag in found for found in tags) > 1)
    if not held:
        return ("Lanes of one MSP that wait on each other",)
    return tuple("the msp tag %s, whose Lanes wait on each other" % tag for tag in held)


def fused_lane_notices(items, lanes, shared_files=()):
    by_name = core._by_name(items)
    _, chained, interfaced = core.lane_pairs(items, shared_files)
    notices = ()
    for number, steps in enumerate(lanes):
        members = tuple(sorted(by_name[name] for name in steps))
        if not _joins_parts(items, members):
            continue
        files = _file_joins(items, members, shared_files)
        chains = tuple((a, b) for a, b in chained if a in members and b in members)
        halves = tuple((a, b) for a, b in interfaced if a in members and b in members)
        links = tuple((held[0], other) for held in files.values() for other in held[1:]) + chains + halves
        joins = (
            _file_words(items, files)
            + _chain_words(items, chains)
            + _interface_words(items, halves)
            + _waiting_words(items, members, links)
        )
        parts = _listed(tuple(dict.fromkeys(_part(items, index) for index in members)))
        notices = notices + (FUSED_LANE % (number, parts, _listed(joins)),)
    return notices


MANIFEST_NAMES = ("__init__.py", "index.ts", "index.js", "mod.rs", "index.d.ts")


def _manifests(item):
    return tuple(
        path
        for path in core._files(item)
        if path.rpartition("/")[2] in MANIFEST_NAMES
    )


def _reaches(items, index, by_name):
    seen = set()
    frontier = list(_producers(items, index, by_name))
    while frontier:
        current = frontier.pop()
        if current in seen:
            continue
        seen.add(current)
        frontier.extend(_producers(items, current, by_name))
    return seen


def _in_package(path, package):
    if package:
        return path.startswith(package + "/")
    return "/" not in path


def _module_owners(items, package, owners):
    return {
        index
        for index, item in enumerate(items)
        if index not in owners
        and any(
            _in_package(path, package) and path.rpartition("/")[2] not in MANIFEST_NAMES
            for path in core._files(item)
        )
    }


def _manifest_owners(items):
    owners = {}
    for index, item in enumerate(items):
        for manifest in _manifests(item):
            owners[manifest] = owners.get(manifest, ()) + (index,)
    return owners


def manifest_gaps(items):
    by_name = core._by_name(items)
    found = []
    for manifest, owners in _manifest_owners(items).items():
        package = manifest.rpartition("/")[0]
        siblings = _module_owners(items, package, frozenset(owners))
        if not siblings:
            continue
        best = max(owners, key=lambda owner: len(_reaches(items, owner, by_name) & siblings))
        reached = _reaches(items, best, by_name) & siblings
        if len(reached) == len(siblings):
            continue
        found.append(
            {
                "owner": best,
                "manifest": manifest,
                "siblings": len(siblings),
                "reached": len(reached),
                "missing": sorted(_name(items, other) for other in siblings - reached),
            }
        )
    return found


def _directory(path):
    return path.rpartition("/")[0]


def _owns_sibling(own, other, directory):
    return any(_directory(path) == directory for path in own - other)


def _manifest_findings(items):
    found = []
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            left, right = _write_set(items[a]), _write_set(items[b])
            shared = left & right
            if len(shared) != 1:
                continue
            manifest = next(iter(shared))
            directory = _directory(manifest)
            if _owns_sibling(left, right, directory) and _owns_sibling(right, left, directory):
                found.append(
                    {
                        "kind": "shared-directory-manifest",
                        "detail": "%s and %s overlap only on %s and each owns another file in %s"
                        % (_name(items, a), _name(items, b), manifest, directory or "."),
                    }
                )
    return found


def _capped(found):
    fused = [entry for entry in found if entry["kind"] == "fused-without-overlap"]
    if len(fused) <= FUSED_SHOWN:
        return found
    kept = [entry for entry in found if entry["kind"] != "fused-without-overlap"]
    return (
        kept
        + fused[:FUSED_SHOWN]
        + [
            {
                "kind": "fused-without-overlap",
                "detail": "%d further fused %s not listed"
                % (
                    len(fused) - FUSED_SHOWN,
                    "pair is" if len(fused) - FUSED_SHOWN == 1 else "pairs are",
                ),
            }
        ]
    )


def _readable(items):
    return isinstance(items, list) and all(isinstance(item, dict) for item in items)


def findings(items, shared_files=()):
    shared = tuple(shared_files or ())
    if not _readable(items):
        return []
    try:
        lanes = core.lane_items(items, shared)
        by_name = core._by_name(items)
    except TypeError:
        return []
    groups = _groups(items)
    found = (
        _chain_findings(items, groups, by_name)
        + _fused_findings(items, lanes, by_name, shared)
        + _manifest_findings(items)
    )
    ranked = sorted(
        found, key=lambda finding: (FINDING_KINDS.index(finding["kind"]), finding["detail"])
    )
    return _capped(ranked)
