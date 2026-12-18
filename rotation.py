"""Pure rotation/sort logic. No Plex calls in here — just lists.

Two compose modes:

  interleave(shows_episodes)
      Round-robin across shows in given order, taking episodes in
      season/episode order until every show is exhausted.

  air_date_sequence(shows_episodes, show_order)
      Combine episodes across shows, sort by:
        (air_date, part_number, show_order_position, season, episode)
      so same-day crossovers line up and "Part 1 / Part 2" episodes
      respect their declared order even when they're on different shows.

Shared helpers:

  splice_index(items)              boundary between watched/in-progress and future
  rebuild_tail(...)                future portion after current playback point
  prune_indices(items, keep_last_n) indices to remove (older watched)
"""

from __future__ import annotations

import re
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Iterable, Protocol


class _Ep(Protocol):
    rating_key: str
    show_rating_key: str
    season: int
    episode: int
    view_count: int
    view_offset_ms: int
    title: str
    air_date: str | None
    kind: str  # 'episode' or 'movie'


@dataclass
class PlaylistItem:
    """Minimal view of a playlist item for rotation logic."""

    rating_key: str
    show_rating_key: str
    season: int
    episode: int
    view_count: int = 0
    view_offset_ms: int = 0
    title: str = ""
    air_date: str | None = None
    kind: str = "episode"  # 'episode' or 'movie' (movies identify by rating_key only)


# --------------------------------------------------------------------------- #
# Part-N detection (for crossover alignment in air-date mode)
# --------------------------------------------------------------------------- #

_PART_PATTERNS = [
    re.compile(r"\b(?:Part|Pt\.?)\s+(\d+)\b", re.IGNORECASE),
    re.compile(r"\((\d+)\)\s*$"),
]


def part_number(title: str | None) -> int:
    """Return the Part N indicated by an episode title (0 if none).

    Recognizes 'Part 1', 'Pt 2', 'Pt. 3', 'The Big Case (1)' etc.
    Episodes without a Part marker return 0, which sorts before Part 1.
    """
    if not title:
        return 0
    for pat in _PART_PATTERNS:
        m = pat.search(title)
        if m:
            try:
                return int(m.group(1))
            except (ValueError, IndexError):
                continue
    return 0


# --------------------------------------------------------------------------- #
# Compose modes
# --------------------------------------------------------------------------- #


def interleave(shows_episodes: list[list[_Ep]]) -> list[_Ep]:
    """Round-robin episodes across shows.

    `shows_episodes` is a list (one entry per show, in rotation order). Each
    entry is that show's episodes already sorted oldest-first. When a show
    runs out, remaining shows continue without it.
    """
    if not shows_episodes:
        return []
    indices = [0] * len(shows_episodes)
    out: list[_Ep] = []
    while True:
        progressed = False
        for i, eps in enumerate(shows_episodes):
            if indices[i] < len(eps):
                out.append(eps[indices[i]])
                indices[i] += 1
                progressed = True
        if not progressed:
            return out


def interleave_weighted(
    shows_episodes: list[list[_Ep]],
    weights: list[int] | None = None,
) -> list[_Ep]:
    """Weighted round-robin: take `weights[i]` episodes from show i per cycle.

    `weights` defaults to all-1 (equivalent to `interleave`). Weight values
    < 1 are clamped to 1 — a 0-weight show would never be taken from, which
    is what removing the show entirely is for.

    When a show has fewer episodes left than its weight asks for, we take
    what's available and advance — no carry-over to the next cycle. This
    keeps the algorithm O(n) and matches the user's expectation that a
    weight is a maximum-per-cycle, not a strict ratio.
    """
    if not shows_episodes:
        return []
    n = len(shows_episodes)
    if weights is None:
        weights = [1] * n
    else:
        weights = [max(1, int(w)) for w in weights]
        # Pad / trim to match n so callers can be a bit sloppy.
        if len(weights) < n:
            weights = weights + [1] * (n - len(weights))
        elif len(weights) > n:
            weights = weights[:n]

    indices = [0] * n
    out: list[_Ep] = []
    while True:
        progressed = False
        for i, eps in enumerate(shows_episodes):
            taken = 0
            while indices[i] < len(eps) and taken < weights[i]:
                out.append(eps[indices[i]])
                indices[i] += 1
                taken += 1
                progressed = True
        if not progressed:
            return out


def interleave_blocks(
    shows_episodes: list[list[_Ep]],
    block_size: int = 1,
) -> list[_Ep]:
    """Block scheduling: take `block_size` from show 0, then `block_size`
    from show 1, etc., then back to show 0. Equivalent to
    `interleave_weighted(shows_episodes, [block_size] * n)`."""
    bs = max(1, int(block_size))
    return interleave_weighted(shows_episodes, [bs] * len(shows_episodes))


# Default active-show count for rotation_slots. Large enough to be a real
# rotation, small enough that extra shows wait instead of all playing at once.
# N >= the number of shows behaves exactly like plain round-robin.
DEFAULT_SLOT_COUNT = 4

# Upper bound for both slot modes. The editor draws one column per slot and
# placement allocates one entry per slot, so an unbounded value from a crafted
# request could exhaust memory.
MAX_SLOT_COUNT = 50


def clamp_slot_count(value) -> int:
    """Slot count limited to 1..MAX_SLOT_COUNT."""
    return max(1, min(MAX_SLOT_COUNT, int(value)))


def interleave_slots(
    shows_episodes: list[list[_Ep]],
    slot_count: int = DEFAULT_SLOT_COUNT,
) -> list[_Ep]:
    """Round-robin across a fixed number of slots, promoting waiting shows.

    The first `slot_count` shows fill the slots. Every show after that waits,
    in the same order. Each round takes one episode from each occupied slot.
    When a show plays its last episode, the next waiting show takes that same
    slot and starts on the following round. Several shows ending in one round
    are replaced left to right. With nothing left to promote, the empty slot
    is skipped and the rotation shrinks.

    `slot_count` below 1 is treated as 1. `slot_count` >= the number of shows
    is exactly `interleave` — nothing is held back. Shows with no episodes
    never take a slot; seating one would leave a hole in the round.
    """
    shows_episodes = [eps for eps in shows_episodes if eps]
    if not shows_episodes:
        return []
    n_slots = max(1, int(slot_count))
    if n_slots >= len(shows_episodes):
        return interleave(shows_episodes)

    waiting: deque[int] = deque(range(len(shows_episodes)))
    slots: list[int | None] = [waiting.popleft() for _ in range(n_slots)]
    cursors = [0] * len(shows_episodes)
    out: list[_Ep] = []

    def _remaining(show_i: int) -> bool:
        return cursors[show_i] < len(shows_episodes[show_i])

    while True:
        progressed = False
        freed: list[int] = []
        for si, show_i in enumerate(slots):
            if show_i is None:
                continue
            if _remaining(show_i):
                out.append(shows_episodes[show_i][cursors[show_i]])
                cursors[show_i] += 1
                progressed = True
                if not _remaining(show_i):
                    freed.append(si)
            else:
                freed.append(si)
        for si in freed:
            slots[si] = waiting.popleft() if waiting else None
        if progressed:
            continue
        if any(show_i is not None and _remaining(show_i) for show_i in slots):
            continue
        if any(_remaining(i) for i in waiting):
            continue
        return out


def _coerce_slot(slot) -> int | None:
    """1-based slot number, or None when the value is missing or not an int."""
    if slot is None or isinstance(slot, bool):
        return None
    try:
        return int(slot)
    except (TypeError, ValueError):
        return None


def _coerce_order(order) -> int:
    """Within-slot order. Missing or junk sorts after any real order."""
    if order is None or isinstance(order, bool):
        return 10**9
    try:
        return int(order)
    except (TypeError, ValueError):
        return 10**9


def place_pinned_shows(
    episode_counts: list[int],
    assignments: list[tuple[int | None, int | None]] | None,
    slot_count: int,
) -> list[tuple[int, int]]:
    """Seat every show in a slot. Returns (slot, order) per show.

    `slot` is 1-based. `order` is 0-based within that slot.

    A show keeps its slot when that slot is inside 1..slot_count. Shows in
    the same slot keep their relative order (`order`, then input order).
    Shows with no slot, or a slot outside 1..slot_count, are appended to the
    shortest slot by episode count. Ties go to the lowest slot number.
    Newcomers are considered in input order, and each one updates the totals
    before the next is placed.
    """
    n = len(episode_counts)
    n_slots = max(1, int(slot_count))
    if assignments is None:
        raw: list[tuple[int | None, int | None]] = [(None, None)] * n
    else:
        raw = list(assignments[:n])
        if len(raw) < n:
            raw.extend((None, None) for _ in range(n - len(raw)))

    buckets: list[list[tuple[int, int]]] = [[] for _ in range(n_slots)]
    seated = [False] * n
    for i, (slot, order) in enumerate(raw):
        slot_n = _coerce_slot(slot)
        if slot_n is None or slot_n < 1 or slot_n > n_slots:
            continue
        buckets[slot_n - 1].append((_coerce_order(order), i))
        seated[i] = True
    for bucket in buckets:
        bucket.sort()

    def _count(i: int) -> int:
        try:
            return max(0, int(episode_counts[i] or 0))
        except (TypeError, ValueError):
            return 0

    totals = [0] * n_slots
    placed: list[tuple[int, int] | None] = [None] * n
    for si, bucket in enumerate(buckets):
        for dense, (_order, show_i) in enumerate(bucket):
            placed[show_i] = (si + 1, dense)
            totals[si] += _count(show_i)

    for i in range(n):
        if seated[i]:
            continue
        si = min(range(n_slots), key=lambda s: (totals[s], s))
        order = sum(1 for p in placed if p is not None and p[0] == si + 1)
        placed[i] = (si + 1, order)
        totals[si] += _count(i)

    return [p if p is not None else (1, i) for i, p in enumerate(placed)]


def resolve_pin_assignments(
    episode_counts: list[int | None],
    assignments: list[tuple[int | None, int | None]] | None,
    slot_count: int,
) -> list[tuple[int | None, int | None]]:
    """Seat shows that can be seated, and leave the rest unassigned.

    A count of None means the episode total is unknown. An unknown show that
    also lacks a slot inside 1..slot_count stays (None, None) so a later sync
    can place it once the length is known. Unknown shows do not change which
    slot a newcomer lands in. A known count of 0 is real: the show is seated
    so a later episode has a slot waiting.
    """
    n = len(episode_counts)
    n_slots = max(1, int(slot_count))
    if assignments is None:
        raw: list[tuple[int | None, int | None]] = [(None, None)] * n
    else:
        raw = list(assignments[:n])
        if len(raw) < n:
            raw.extend((None, None) for _ in range(n - len(raw)))

    include: list[int] = []
    for i, count in enumerate(episode_counts):
        slot_n = _coerce_slot(raw[i][0])
        valid = slot_n is not None and 1 <= slot_n <= n_slots
        if count is None and not valid:
            continue
        include.append(i)

    if not include:
        return [(None, None)] * n

    sub_counts = [0 if episode_counts[i] is None else max(0, int(episode_counts[i] or 0))
                  for i in include]
    sub_assign = [raw[i] for i in include]
    placed_sub = place_pinned_shows(sub_counts, sub_assign, n_slots)
    out: list[tuple[int | None, int | None]] = [(None, None)] * n
    for i, placed in zip(include, placed_sub):
        out[i] = placed
    return out


def group_pinned_shows(shows: list[dict], slot_count: int) -> list[list[dict]]:
    """Group editor rows into slots, placing anyone without a valid slot.

    Each row is a dict with `episodes`, `slot`, and `order`. The same dict
    objects come back, ordered within each slot. Empty slots are empty lists
    so the editor can still draw them.
    """
    n_slots = max(1, int(slot_count))
    counts = []
    assignments = []
    for show in shows:
        try:
            counts.append(max(0, int(show.get("episodes") or 0)))
        except (TypeError, ValueError):
            counts.append(0)
        assignments.append((show.get("slot"), show.get("order")))
    placed = place_pinned_shows(counts, assignments, n_slots)
    buckets: list[list[tuple[int, dict]]] = [[] for _ in range(n_slots)]
    for show, (slot, order) in zip(shows, placed):
        buckets[slot - 1].append((order, show))
    return [[show for _order, show in sorted(bucket)] for bucket in buckets]


# Suggest Slots: how far a slot may be from the longest show, in percent.
DEFAULT_SLOT_TOLERANCE = 10


def _pack_longest_first(
    counts: list[int | None], order: list[int], n_slots: int,
) -> tuple[list[list[int]], list[int]]:
    """Deal `order` into slots, each show going to the shortest slot so far."""
    slots: list[list[int]] = [[] for _ in range(n_slots)]
    totals = [0] * n_slots
    for i in order:
        # An empty slot wins a tie so zero-length shows spread out too.
        si = min(range(n_slots), key=lambda s: (totals[s], len(slots[s]), s))
        slots[si].append(i)
        totals[si] += counts[i] or 0
    return slots, totals


def _slot_deviation(totals: list[int], target: int) -> float:
    """Worst distance of any slot from `target`, as a percent of it."""
    return max(abs(t - target) for t in totals) * 100.0 / target


def suggest_pinned_slots(
    episode_counts: list[int | None],
    current_slots: list[int | None] | None = None,
    slot_count: int = DEFAULT_SLOT_COUNT,
    *,
    auto_count: bool = False,
    tolerance: float = DEFAULT_SLOT_TOLERANCE,
) -> dict:
    """Propose a balanced Pinned Slots layout. Pure; nothing is stored.

    Shows are packed longest first, each into the currently shortest slot.
    Equal lengths keep input order, so the same input always gives the same
    layout. A count of None is unknown: that show stays in its current slot,
    after the packed shows, and never influences the balance. If its slot no
    longer exists it goes to the shortest one.

    With `auto_count`, the slot count is chosen too. The target length is the
    longest single show, and the largest count that keeps every slot within
    `tolerance` percent of it wins. If no count manages that, the closest one
    is used. Auto never picks one slot, because one slot is not a rotation;
    with fewer than two countable shows the current count is kept.

    Returns {"slot_count", "placements": [(slot, order)], "totals",
    "deviation", "within_tolerance"}. `slot` is 1-based. `deviation` and
    `within_tolerance` are None unless `auto_count` picked the count.
    """
    counts = [None if c is None else max(0, int(c)) for c in episode_counts]
    current = list(current_slots or [])
    current += [None] * (len(counts) - len(current))
    n_slots = clamp_slot_count(slot_count)
    known = sorted(
        (i for i, c in enumerate(counts) if c is not None),
        key=lambda i: (-counts[i], i),
    )
    playable = sum(1 for i in known if counts[i])
    target = counts[known[0]] if known else 0

    deviation = within = None
    if auto_count and playable >= 2:
        best = None
        for n in range(2, min(playable, MAX_SLOT_COUNT) + 1):
            dev = _slot_deviation(_pack_longest_first(counts, known, n)[1], target)
            ok = dev <= tolerance
            # Inside tolerance: more slots wins. Outside: closest wins, and
            # fewer slots breaks a tie.
            rank = (1, n, 0.0) if ok else (0, -dev, -n)
            if best is None or rank > best[0]:
                best = (rank, n, dev, ok)
        _rank, n_slots, deviation, within = best

    slots, totals = _pack_longest_first(counts, known, n_slots)
    for i, count in enumerate(counts):
        if count is not None:
            continue
        slot = _coerce_slot(current[i])
        if slot is None or not 1 <= slot <= n_slots:
            slot = min(range(n_slots), key=lambda s: (totals[s], s)) + 1
        slots[slot - 1].append(i)

    placements: list[tuple[int, int]] = [(1, 0)] * len(counts)
    for si, members in enumerate(slots):
        for order, i in enumerate(members):
            placements[i] = (si + 1, order)
    return {
        "slot_count": n_slots,
        "placements": placements,
        "totals": totals,
        "deviation": deviation,
        "within_tolerance": within,
    }


def interleave_pinned(
    shows_episodes: list[list[_Ep]],
    slot_count: int = DEFAULT_SLOT_COUNT,
    assignments: list[tuple[int | None, int | None]] | None = None,
) -> list[_Ep]:
    """Round-robin across slots. Each slot plays its shows back to back.

    Shows in a slot form one queue: every episode of the first show, then
    every episode of the next show, and so on. Each round takes one episode
    from each slot that still has one. An empty slot, or a slot whose shows
    have all finished, is skipped. With one show per slot and a slot count
    equal to the number of shows, this is plain round-robin.

    Assignments outside 1..slot_count, and shows with no assignment, are
    placed into the shortest slot (fewest episodes, lowest slot number
    wins a tie) before the queues are built.
    """
    if not shows_episodes:
        return []
    n_slots = max(1, int(slot_count))
    placed = place_pinned_shows(
        [len(eps) for eps in shows_episodes], assignments, n_slots,
    )
    members: list[list[tuple[int, int]]] = [[] for _ in range(n_slots)]
    for i, (slot, order) in enumerate(placed):
        members[slot - 1].append((order, i))
    queues: list[list[_Ep]] = []
    for group in members:
        group.sort()
        queue: list[_Ep] = []
        for _order, i in group:
            queue.extend(shows_episodes[i])
        queues.append(queue)

    cursors = [0] * n_slots
    out: list[_Ep] = []
    while True:
        progressed = False
        for si, queue in enumerate(queues):
            if cursors[si] < len(queue):
                out.append(queue[cursors[si]])
                cursors[si] += 1
                progressed = True
        if not progressed:
            return out


def shuffle_chronological(
    shows_episodes: list[list[_Ep]],
    seed: int | None = None,
) -> list[_Ep]:
    """Random sequence with two constraints:

    1. Each show's own episodes stay in their input (chronological) order.
       We never reorder within a show.
    2. No two episodes from the same show play back-to-back, when avoidable.

    The algorithm: at each step, pick uniformly at random among the shows
    whose head episode is allowed (i.e. not the show we just took from). If
    that filter leaves no candidates, fall back to any show with episodes
    remaining — i.e. when one show has many more episodes than the rest,
    eventually we have no choice but to take consecutive episodes from it.

    `seed` makes the output deterministic for the same input + seed. None
    seeds from system time (effectively random per call). Callers that
    want a stable result across syncs (e.g. for a "shuffle once and lock
    it" UX) should persist the seed and pass it back.
    """
    import random as _random
    rng = _random.Random(seed)

    indices = [0] * len(shows_episodes)
    remaining_lengths = [len(eps) for eps in shows_episodes]
    out: list[_Ep] = []
    last_show = -1

    while True:
        candidates = [i for i, rem in enumerate(remaining_lengths) if rem > 0 and i != last_show]
        if not candidates:
            # Forced fall-back: any show still has episodes? Take from it.
            candidates = [i for i, rem in enumerate(remaining_lengths) if rem > 0]
            if not candidates:
                return out
        pick = rng.choice(candidates)
        out.append(shows_episodes[pick][indices[pick]])
        indices[pick] += 1
        remaining_lengths[pick] -= 1
        last_show = pick


def air_date_sequence(
    shows_episodes: list[list[_Ep]],
    show_order: list[str] | None = None,
    crossover_map: dict[tuple[str, int, int], tuple[int, int]] | None = None,
) -> list[_Ep]:
    """Combine episodes across shows and sort by air date.

    Sort key: (air_date, crossover_info, part_number, show_order_index,
    season, episode).

    - Same-day episodes naturally end up adjacent.
    - Manually defined crossover groups sort before auto-detected Part N on
      the same day, with group members in user-defined sort_index order.
    - Then part_number captures Part 1/Part 2/etc. for non-grouped episodes.
    - Then user-defined show order as a tie-break.
    """
    if not shows_episodes:
        return []
    pos = {key: i for i, key in enumerate(show_order or [])}

    def key(ep: _Ep):
        g = (
            crossover_map.get((ep.show_rating_key, ep.season, ep.episode))
            if crossover_map
            else None
        )
        return (
            ep.air_date or "0000-00-00",
            (0, g[0], g[1]) if g else (1, 0, 0),
            part_number(ep.title),
            pos.get(ep.show_rating_key, 1 << 30),
            ep.season,
            ep.episode,
        )

    combined: list[_Ep] = []
    for eps in shows_episodes:
        combined.extend(eps)
    combined.sort(key=key)
    return combined


def compose(
    shows_episodes: list[list[_Ep]],
    mode: str = "rotation",
    show_order: list[str] | None = None,
    *,
    weights: list[int] | None = None,
    block_size: int = 1,
    shuffle_seed: int | None = None,
    crossover_map: dict[tuple[str, int, int], tuple[int, int]] | None = None,
    slot_count: int = DEFAULT_SLOT_COUNT,
    pin_assignments: list[tuple[int | None, int | None]] | None = None,
) -> list[_Ep]:
    """Pick a compose strategy by mode name.

    Modes:
      - 'rotation'              → interleave (round-robin)
      - 'rotation_slots'        → interleave_slots(slot_count=...)
      - 'pinned_slots'          → interleave_pinned(slot_count, pin_assignments)
      - 'rotation_weighted'     → interleave_weighted(weights=...)
      - 'rotation_blocks'       → interleave_blocks(block_size=...)
      - 'air_date'              → air_date_sequence(show_order=...)
      - 'shuffle_chronological' → shuffle_chronological(seed=shuffle_seed)
    """
    if mode == "air_date":
        return air_date_sequence(shows_episodes, show_order, crossover_map)
    if mode == "rotation_weighted":
        return interleave_weighted(shows_episodes, weights)
    if mode == "rotation_blocks":
        return interleave_blocks(shows_episodes, block_size)
    if mode == "rotation_slots":
        return interleave_slots(shows_episodes, slot_count)
    if mode == "pinned_slots":
        return interleave_pinned(shows_episodes, slot_count, pin_assignments)
    if mode == "shuffle_chronological":
        return shuffle_chronological(shows_episodes, shuffle_seed)
    return interleave(shows_episodes)


# Tuple of every accepted sort_mode value. Single source of truth.
VALID_SORT_MODES = (
    "rotation",
    "rotation_slots",
    "pinned_slots",
    "rotation_weighted",
    "rotation_blocks",
    "air_date",
    "shuffle_chronological",
)

# These modes build the full run (watched episodes included) and then drop
# what has already played, so a sync cannot reshuffle slot positions.
FULL_HISTORY_MODES = ("rotation_slots", "pinned_slots")


# --------------------------------------------------------------------------- #
# Splice + rebuild
# --------------------------------------------------------------------------- #


def splice_index(items: list[PlaylistItem]) -> int:
    """Index just past the last item the user has played or started."""
    last_touched = -1
    for i, item in enumerate(items):
        if item.view_count > 0 or item.view_offset_ms > 0:
            last_touched = i
    return last_touched + 1


def rebuild_tail(
    kept_items: list[PlaylistItem],
    shows_episodes_in_order: list[list[_Ep]],
    mode: str = "rotation",
    show_order: list[str] | None = None,
    *,
    weights: list[int] | None = None,
    block_size: int = 1,
    shuffle_seed: int | None = None,
    crossover_map: dict[tuple[str, int, int], tuple[int, int]] | None = None,
    slot_count: int = DEFAULT_SLOT_COUNT,
    pin_assignments: list[tuple[int | None, int | None]] | None = None,
    unwatched_tail: bool = False,
) -> list[_Ep]:
    """Compute the new "future" portion of a playlist.

    Modes:
      - rotation / rotation_weighted / rotation_blocks: drop kept episodes
        from each show's remainder list, then interleave the remainders with
        the appropriate algorithm. Preserves each show's position in the
        rotation when one of its episodes has already played.
      - rotation_slots / pinned_slots: compose the FULL sequence (watched
        episodes included, so a finished show stays in its slot until its
        real last episode), then drop kept items. Re-dealing only the
        leftovers would promote waiting shows too early and scramble slot
        positions on every sync. `unwatched_tail` also drops any episode
        with view_count > 0, for playlists that should not put already-watched
        episodes back. Pinned slots use `pin_assignments` (parallel to the
        show list): (slot, order) with slot 1-based. Missing or out-of-range
        slots are filled by the shortest-slot rule inside the full sequence.
      - air_date / shuffle_chronological: compose the FULL canonical sequence
        using all input episodes, then drop kept ones. Preserves the
        sequence's original ordering for the unplayed tail.
    """
    kept_by_show: dict[str, set[tuple[int, int]]] = {}
    kept_movie_keys: set[str] = set()
    for it in kept_items:
        if getattr(it, "kind", "episode") == "movie":
            kept_movie_keys.add(it.rating_key)
        else:
            kept_by_show.setdefault(it.show_rating_key, set()).add((it.season, it.episode))

    def _is_kept(e: _Ep) -> bool:
        if getattr(e, "kind", "episode") == "movie":
            return e.rating_key in kept_movie_keys
        return (e.season, e.episode) in kept_by_show.get(e.show_rating_key, set())

    if mode in FULL_HISTORY_MODES:
        if mode == "pinned_slots":
            full = interleave_pinned(
                shows_episodes_in_order, slot_count, pin_assignments,
            )
        else:
            full = interleave_slots(shows_episodes_in_order, slot_count)
        tail = [e for e in full if not _is_kept(e)]
        if unwatched_tail:
            tail = [e for e in tail if getattr(e, "view_count", 0) == 0]
        return tail

    if mode in ("rotation", "rotation_weighted", "rotation_blocks"):
        remainders: list[list[_Ep]] = []
        for eps in shows_episodes_in_order:
            if not eps:
                remainders.append([])
                continue
            remainders.append([e for e in eps if not _is_kept(e)])
        if mode == "rotation_weighted":
            return interleave_weighted(remainders, weights)
        if mode == "rotation_blocks":
            return interleave_blocks(remainders, block_size)
        return interleave(remainders)

    # air_date and shuffle_chronological: compose full, then drop kept.
    full = compose(
        shows_episodes_in_order, mode=mode, show_order=show_order,
        weights=weights, block_size=block_size, shuffle_seed=shuffle_seed,
        crossover_map=crossover_map, slot_count=slot_count,
        pin_assignments=pin_assignments,
    )
    return [e for e in full if not _is_kept(e)]


def prune_indices_for_counts(view_counts: list[int], keep_last_n: int) -> list[int]:
    """Indices (into an ordered list) of WATCHED items that should be removed.

    Rule: keep all unwatched items; keep the last `keep_last_n` watched items;
    remove watched items older than that. `view_counts[i] > 0` means watched.
    Pure: takes only the ordered play counts, so any caller (playlist items OR
    a franchise's resolved library keys) can use it.
    """
    if keep_last_n < 0:
        keep_last_n = 0
    watched_positions = [i for i, c in enumerate(view_counts) if c > 0]
    if len(watched_positions) <= keep_last_n:
        return []
    cutoff = watched_positions[-keep_last_n] if keep_last_n > 0 else len(view_counts)
    return [i for i in watched_positions if i < cutoff]


def prune_indices(items: list[PlaylistItem], keep_last_n: int) -> list[int]:
    """Return playlist indices that should be removed. See prune_indices_for_counts."""
    return prune_indices_for_counts([it.view_count for it in items], keep_last_n)


def dedupe_preserving_order(items: Iterable[_Ep]) -> list[_Ep]:
    """Drop duplicates by rating_key, keeping the first occurrence."""
    seen: OrderedDict[str, _Ep] = OrderedDict()
    for it in items:
        if it.rating_key not in seen:
            seen[it.rating_key] = it
    return list(seen.values())
