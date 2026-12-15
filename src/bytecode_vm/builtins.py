"""Native functions available to every program.

Natives receive plain Python values (see :mod:`bytecode_vm.values`) and may
raise ``TypeError``/``ValueError``; the VM converts those into runtime errors
that carry the calling line.
"""

from __future__ import annotations

import math

from .errors import VMRuntimeError
from .values import (
    Closure,
    NativeFunction,
    TinyList,
    TinyMap,
    equal,
    format_number,
    map_key,
    to_repr,
    to_str,
    truthy,
    type_name,
    unmap_key,
)


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _need_num(name: str, v):
    if not _is_num(v):
        raise TypeError(f"expected a number, got {type_name(v)}")
    return v


def _need_int(name: str, v) -> int:
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, bool) or not isinstance(v, int):
        raise TypeError(f"expected an integer, got {type_name(v)}")
    return v


def _need_list(v) -> TinyList:
    if not isinstance(v, TinyList):
        raise TypeError(f"expected a list, got {type_name(v)}")
    return v


def _need_map(v) -> TinyMap:
    if not isinstance(v, TinyMap):
        raise TypeError(f"expected a map, got {type_name(v)}")
    return v


def _need_str(v) -> str:
    if not isinstance(v, str):
        raise TypeError(f"expected a string, got {type_name(v)}")
    return v


def _need_fn(v):
    if not isinstance(v, (Closure, NativeFunction)):
        raise TypeError(f"expected a function, got {type_name(v)}")
    return v


# ------------------------------------------------------------------- core


def b_len(v):
    if isinstance(v, (str, TinyList, TinyMap)):
        return len(v)
    raise TypeError(f"{type_name(v)} has no length")


def b_type(v):
    return type_name(v)


def b_str(v):
    return to_str(v)


def b_repr(v):
    return to_repr(v)


def b_num(v):
    if _is_num(v):
        return v
    if isinstance(v, str):
        text = v.strip().replace("_", "")
        try:
            return int(text)
        except ValueError:
            try:
                return float(text)
            except ValueError:
                raise ValueError(f"cannot convert {v!r} to a number") from None
    if isinstance(v, bool):
        return 1 if v else 0
    raise TypeError(f"cannot convert {type_name(v)} to a number")


def b_int(v):
    n = b_num(v)
    if isinstance(n, float) and (math.isinf(n) or math.isnan(n)):
        raise ValueError("cannot convert inf or nan to an integer")
    return int(n)


def b_bool(v):
    return truthy(v)


def b_abs(v):
    return abs(_need_num("abs", v))


def b_min(*args):
    items = _need_list(args[0]).items if len(args) == 1 else list(args)
    if not items:
        raise ValueError("min of an empty sequence")
    best = items[0]
    for x in items[1:]:
        if _cmp_lt(x, best):
            best = x
    return best


def b_max(*args):
    items = _need_list(args[0]).items if len(args) == 1 else list(args)
    if not items:
        raise ValueError("max of an empty sequence")
    best = items[0]
    for x in items[1:]:
        if _cmp_lt(best, x):
            best = x
    return best


def _cmp_lt(a, b) -> bool:
    if _is_num(a) and _is_num(b):
        return a < b
    if isinstance(a, str) and isinstance(b, str):
        return a < b
    raise TypeError(f"cannot compare {type_name(a)} and {type_name(b)}")


def b_floor(v):
    return math.floor(_need_num("floor", v))


def b_ceil(v):
    return math.ceil(_need_num("ceil", v))


def b_round(v, digits=None):
    _need_num("round", v)
    if digits is None:
        return int(round(v))
    return round(v, _need_int("round", digits))


def b_sqrt(v):
    n = _need_num("sqrt", v)
    if n < 0:
        raise ValueError("square root of a negative number")
    r = math.sqrt(n)
    return int(r) if isinstance(n, int) and int(r) * int(r) == n else r


def b_pow(a, b):
    _need_num("pow", a)
    _need_num("pow", b)
    if isinstance(a, int) and isinstance(b, int) and b >= 0:
        if b > 10_000:
            raise ValueError("exponent too large")
        return a ** b
    return float(a) ** float(b)


def b_clock(vm):
    """Deterministic clock: returns the number of executed instructions so far."""
    return vm.steps


def b_range(*args):
    ints = [_need_int("range", a) for a in args]
    if len(ints) == 1:
        start, stop, step = 0, ints[0], 1
    elif len(ints) == 2:
        start, stop, step = ints[0], ints[1], 1
    elif len(ints) == 3:
        start, stop, step = ints
    else:
        raise TypeError("range expects 1 to 3 arguments")
    if step == 0:
        raise ValueError("range step cannot be zero")
    count = len(range(start, stop, step))
    if count > 1_000_000:
        raise ValueError("range too large (limit 1000000 items)")
    return TinyList(range(start, stop, step))


# ------------------------------------------------------------------ lists


def b_push(lst, v):
    _need_list(lst).items.append(v)
    return lst


def b_pop(lst):
    items = _need_list(lst).items
    if not items:
        raise IndexError("pop from an empty list")
    return items.pop()


def b_insert(lst, idx, v):
    items = _need_list(lst).items
    i = _need_int("insert", idx)
    if i < 0:
        i += len(items) + 1
    if not 0 <= i <= len(items):
        raise IndexError(f"insert position {idx} out of range")
    items.insert(i, v)
    return lst


def b_remove_at(lst, idx):
    items = _need_list(lst).items
    i = _need_int("remove_at", idx)
    if i < 0:
        i += len(items)
    if not 0 <= i < len(items):
        raise IndexError(f"index {idx} out of range")
    return items.pop(i)


def b_slice(seq, start, stop=None):
    s = _need_int("slice", start)
    e = None if stop is None else _need_int("slice", stop)
    if isinstance(seq, TinyList):
        return TinyList(seq.items[s:e])
    if isinstance(seq, str):
        return seq[s:e]
    raise TypeError(f"cannot slice a {type_name(seq)} value")


def b_reverse(seq):
    if isinstance(seq, TinyList):
        return TinyList(reversed(seq.items))
    if isinstance(seq, str):
        return seq[::-1]
    raise TypeError(f"cannot reverse a {type_name(seq)} value")


def b_index_of(seq, v):
    if isinstance(seq, TinyList):
        for i, x in enumerate(seq.items):
            if equal(x, v):
                return i
        return -1
    if isinstance(seq, str):
        return seq.find(_need_str(v))
    raise TypeError(f"cannot search a {type_name(seq)} value")


def b_contains(container, v):
    if isinstance(container, TinyMap):
        try:
            return map_key(v) in container.entries
        except TypeError:
            return False
    return b_index_of(container, v) != -1


def b_sort(vm, lst, key=None):
    items = list(_need_list(lst).items)
    if key is not None:
        _need_fn(key)
        decorated = [(vm.call(key, x), i, x) for i, x in enumerate(items)]
    else:
        decorated = [(x, i, x) for i, x in enumerate(items)]
    import functools

    def cmp(a, b):
        if _cmp_lt(a[0], b[0]):
            return -1
        if _cmp_lt(b[0], a[0]):
            return 1
        return a[1] - b[1]

    decorated.sort(key=functools.cmp_to_key(cmp))
    return TinyList(x for _, _, x in decorated)


def b_map(vm, fn, lst):
    _need_fn(fn)
    return TinyList(vm.call(fn, x) for x in list(_need_list(lst).items))


def b_filter(vm, fn, lst):
    _need_fn(fn)
    return TinyList(x for x in list(_need_list(lst).items) if truthy(vm.call(fn, x)))


def b_reduce(vm, fn, lst, initial=None):
    _need_fn(fn)
    items = list(_need_list(lst).items)
    if initial is None:
        if not items:
            raise ValueError("reduce of an empty list with no initial value")
        acc, rest = items[0], items[1:]
    else:
        acc, rest = initial, items
    for x in rest:
        acc = vm.call(fn, acc, x)
    return acc


def b_join(lst, sep=""):
    return _need_str(sep).join(to_str(x) for x in _need_list(lst).items)


def b_sum(lst):
    total = 0
    for x in _need_list(lst).items:
        total += _need_num("sum", x)
    return total


# -------------------------------------------------------------------- maps


def b_keys(m):
    return TinyList(unmap_key(k) for k in _need_map(m).entries)


def b_values(m):
    return TinyList(_need_map(m).entries.values())


def b_has(m, k):
    try:
        return map_key(k) in _need_map(m).entries
    except TypeError:
        return False


def b_get(m, k, default=None):
    return _need_map(m).entries.get(map_key(k), default)


def b_delete(m, k):
    entries = _need_map(m).entries
    key = map_key(k)
    if key not in entries:
        return False
    del entries[key]
    return True


# ----------------------------------------------------------------- strings


def b_split(s, sep=None):
    _need_str(s)
    if sep is not None and _need_str(sep) == "":
        return TinyList(list(s))
    return TinyList(s.split(sep))


def b_upper(s):
    return _need_str(s).upper()


def b_lower(s):
    return _need_str(s).lower()


def b_trim(s):
    return _need_str(s).strip()


def b_replace(s, old, new):
    return _need_str(s).replace(_need_str(old), _need_str(new))


def b_starts_with(s, prefix):
    return _need_str(s).startswith(_need_str(prefix))


def b_ends_with(s, suffix):
    return _need_str(s).endswith(_need_str(suffix))


def b_chr(n):
    return chr(_need_int("chr", n))


def b_ord(s):
    if not isinstance(s, str) or len(s) != 1:
        raise TypeError("ord expects a single-character string")
    return ord(s)


def b_format(fmt, *args):
    """Replace each ``{}`` in ``fmt`` with the next argument."""
    _need_str(fmt)
    out = []
    it = iter(args)
    i = 0
    while i < len(fmt):
        if fmt.startswith("{{", i):
            out.append("{")
            i += 2
        elif fmt.startswith("}}", i):
            out.append("}")
            i += 2
        elif fmt.startswith("{}", i):
            try:
                out.append(to_str(next(it)))
            except StopIteration:
                raise ValueError("not enough arguments for format string") from None
            i += 2
        else:
            out.append(fmt[i])
            i += 1
    return "".join(out)


# ------------------------------------------------------------------ errors


def b_assert(vm, cond, message="assertion failed"):
    if not truthy(cond):
        raise vm.error(to_str(message))
    return None


def b_error(vm, message):
    raise vm.error(to_str(message))


def b_copy(v):
    if isinstance(v, TinyList):
        return TinyList(v.items)
    if isinstance(v, TinyMap):
        return TinyMap(v.entries)
    return v


NATIVES = [
    # name, arity (None = variadic), function, min_arity, wants_vm
    ("len", 1, b_len, 0, False),
    ("type", 1, b_type, 0, False),
    ("str", 1, b_str, 0, False),
    ("repr", 1, b_repr, 0, False),
    ("num", 1, b_num, 0, False),
    ("int", 1, b_int, 0, False),
    ("bool", 1, b_bool, 0, False),
    ("abs", 1, b_abs, 0, False),
    ("min", None, b_min, 1, False),
    ("max", None, b_max, 1, False),
    ("floor", 1, b_floor, 0, False),
    ("ceil", 1, b_ceil, 0, False),
    ("round", None, b_round, 1, False),
    ("sqrt", 1, b_sqrt, 0, False),
    ("pow", 2, b_pow, 0, False),
    ("clock", 0, b_clock, 0, True),
    ("range", None, b_range, 1, False),
    ("push", 2, b_push, 0, False),
    ("pop", 1, b_pop, 0, False),
    ("insert", 3, b_insert, 0, False),
    ("remove_at", 2, b_remove_at, 0, False),
    ("slice", None, b_slice, 2, False),
    ("reverse", 1, b_reverse, 0, False),
    ("index_of", 2, b_index_of, 0, False),
    ("contains", 2, b_contains, 0, False),
    ("sort", None, b_sort, 1, True),
    ("map", 2, b_map, 0, True),
    ("filter", 2, b_filter, 0, True),
    ("reduce", None, b_reduce, 2, True),
    ("join", None, b_join, 1, False),
    ("sum", 1, b_sum, 0, False),
    ("keys", 1, b_keys, 0, False),
    ("values", 1, b_values, 0, False),
    ("has", 2, b_has, 0, False),
    ("get", None, b_get, 2, False),
    ("delete", 2, b_delete, 0, False),
    ("split", None, b_split, 1, False),
    ("upper", 1, b_upper, 0, False),
    ("lower", 1, b_lower, 0, False),
    ("trim", 1, b_trim, 0, False),
    ("replace", 3, b_replace, 0, False),
    ("starts_with", 2, b_starts_with, 0, False),
    ("ends_with", 2, b_ends_with, 0, False),
    ("chr", 1, b_chr, 0, False),
    ("ord", 1, b_ord, 0, False),
    ("format", None, b_format, 1, False),
    ("assert", None, b_assert, 1, True),
    ("error", 1, b_error, 0, True),
    ("copy", 1, b_copy, 0, False),
]

# Natives whose maximum argument count is bounded although they are variadic.
MAX_ARGS = {"round": 2, "slice": 3, "sort": 2, "reduce": 3, "join": 2, "get": 3, "split": 2, "assert": 2, "range": 3}


def install(vm) -> None:
    for name, arity, fn, min_arity, wants_vm in NATIVES:
        limit = MAX_ARGS.get(name)
        if limit is not None:
            fn = _limit(name, fn, limit, wants_vm)
        vm.define_native(name, arity, fn, min_arity, wants_vm)


def _limit(name, fn, limit, wants_vm):
    def wrapper(*args):
        n = len(args) - (1 if wants_vm else 0)
        if n > limit:
            raise TypeError(f"expects at most {limit} argument(s), got {n}")
        return fn(*args)

    wrapper.__name__ = fn.__name__
    return wrapper


__all__ = ["install", "NATIVES", "format_number", "VMRuntimeError"]
