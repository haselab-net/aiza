"""Which of aiza-backend's locks is taken while which is held, read from its source (test_lock_order).

The module's own locks: a name bound to threading.Lock()/RLock() at the top, or a `def _..._lock(key)` that gives
one per key, told apart by name only; and a function's own name for one (`op = _session_op_lock(sid)`). Held: inside
its `with`; after stack.enter_context(<lock>) to the end of that stack's with; after <lock>.acquire() to the end of
the function, let go or not. What the calls made meanwhile reach is found by name: functions of the module, a
class's own methods, functions defined inside.

Not seen: a function handed over as a value (a thread's target, a callback, a lambda) and waiting for a thread; a
context manager of one's own that holds a lock (SAME names the one there is); a lock kept in an object or another
module; one key's lock taken while another key's of the same name is held.
"""
import ast
import collections
import functools
import re
import sys
from pathlib import Path

FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
# One name for two; the file lock is one per path; both of _wake_and_op_lock's.
SAME = {"_links_lock": ("_mail_delivery_lock",), "_wake_and_op_lock": ("_wake_lock", "_session_op_lock")}
# create_session is wrapped after its def (_with_notice_registration): every call of it takes _wake_lock.
WRAPPED = {"create_session": "_wake_lock"}


def _inside(nodes):
    """All nodes below, but not what a def, a lambda or a class in there holds."""
    todo = list(nodes)
    while todo:
        n = todo.pop()
        if isinstance(n, FUNCS + (ast.Lambda, ast.ClassDef)):
            continue
        yield n
        todo.extend(ast.iter_child_nodes(n))


def _defs(node):
    todo, out = list(ast.iter_child_nodes(node)), {}
    while todo:
        n = todo.pop()
        if isinstance(n, FUNCS):
            out[n.name] = n
        elif not isinstance(n, (ast.ClassDef, ast.Lambda)):
            todo.extend(ast.iter_child_nodes(n))
    return out


@functools.lru_cache(None)
def _defs_of(f):
    return _defs(f)


class Order:
    """edges: {(held, taken): [where]}. `but`: calls that never take a lock though the source reads so,
    {(caller, callee): lock}."""

    def __init__(self, source, but=None):
        self.locks = {m: (m,) for m in re.findall(r"^(\w+) *= *threading\.R?Lock\(\)", source, re.M)}
        self.locks.update({m: (m,) for m in re.findall(r"^def (_\w*lock)\(", source, re.M)})
        self.locks.update(SAME)
        self.plain = set(re.findall(r"^(\w+) *= *threading\.Lock\(\)", source, re.M))     # not re-entrant
        self.but, self.met = but or {}, set()
        self.scope = {}         # function -> (the defs it sees, outermost first, its class's methods)
        self._place(ast.parse(source), [], None)
        self.alias = {f: self._aliases(f) for f in self.scope}
        self.takes = {f: list(self._taken(f)) for f in self.scope}
        self.calls = {f: self._called(f) for f in self.scope}
        self.way = self._ways()
        self.edges = collections.defaultdict(list)
        for f in self.scope:
            self._held(f)

    def _place(self, node, seen, methods):
        inner = _defs(node)
        seen = seen + [inner]
        for f in inner.values():
            self.scope[f] = (seen, methods)
            self._place(f, seen, methods)
        for c in ast.iter_child_nodes(node):
            if isinstance(c, ast.ClassDef):
                own = _defs(c)
                for f in own.values():
                    self.scope[f] = (seen, own)
                    self._place(f, seen, own)

    def _aliases(self, f):
        """{a name of f's own set to a lock (`op = _session_op_lock(sid)`): which}"""
        def lock(v):
            if isinstance(v, ast.IfExp):
                return lock(v.body) + lock(v.orelse)
            named = v.func if isinstance(v, ast.Call) else v
            return tuple(self._locks_in(v)) if isinstance(named, ast.Name) and named.id in self.locks else ()
        out = collections.defaultdict(tuple)
        for n in _inside(f.body):
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name) and t.id not in self.locks:
                        out[t.id] += lock(n.value)
        return {k: v for k, v in out.items() if v}

    def _locks_in(self, expr, f=None):
        alias = self.alias[f] if f is not None else {}
        for n in ast.walk(expr):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "_chat_file_lock":
                yield f"_chat_file_lock({ast.unparse(n.args[0])})"
            elif isinstance(n, ast.Name) and n.id in self.locks and n.id != "_chat_file_lock":
                yield from self.locks[n.id]
            elif isinstance(n, ast.Name) and n.id in alias:
                yield from alias[n.id]

    def _taken(self, f):
        """(lock, line)"""
        for n in _inside(f.body):
            if isinstance(n, (ast.With, ast.AsyncWith)):
                for i in n.items:
                    for x in self._locks_in(i.context_expr, f):
                        yield x, n.lineno
            elif isinstance(n, ast.Call):
                if isinstance(n.func, ast.Attribute) and n.func.attr in ("acquire", "enter_context"):
                    for x in self._locks_in(n, f):
                        yield x, n.lineno
                elif isinstance(n.func, ast.Name) and n.func.id in WRAPPED:
                    yield WRAPPED[n.func.id], n.lineno

    def _callee(self, f, call):
        seen, methods = self.scope[f]
        c = call.func
        if isinstance(c, ast.Name):
            return next((d[c.id] for d in [_defs_of(f)] + seen[::-1] if c.id in d), None)
        return (methods.get(c.attr) if methods and isinstance(c, ast.Attribute)
                and isinstance(c.value, ast.Name) and c.value.id == "self" else None)

    def _called(self, f):
        """(the function, line)"""
        calls = [(self._callee(f, n), n.lineno) for n in _inside(f.body) if isinstance(n, ast.Call)]
        return [c for c in calls if c[0] is not None]

    def _not(self, f, to, lock):
        if self.but.get((f.name, to.name)) != lock:
            return False
        self.met.add((f.name, to.name))
        return True

    def _ways(self):
        """{function: {lock it takes, itself or by what it calls: the way there}}"""
        callers = collections.defaultdict(list)
        for f, calls in self.calls.items():
            for to, line in calls:
                callers[to].append((f, line))
        way = {f: {} for f in self.scope}
        first = collections.defaultdict(list)
        for f, taken in self.takes.items():
            for lock, line in taken:
                if lock not in way[f]:
                    way[f][lock] = f":{line}"
                    first[lock].append(f)
        for lock, fs in first.items():
            todo = collections.deque(fs)
            while todo:
                to = todo.popleft()
                for f, line in callers[to]:
                    if lock not in way[f] and not self._not(f, to, lock):
                        way[f][lock] = f"{to.name}@{line} > {way[to][lock]}"
                        todo.append(f)
        return way

    def _held(self, f):
        """The edges of one function: its nodes in the order written, with what it holds there -- a with's to its
        end, enter_context's to the end of that ExitStack's with, acquire's to the end of the function (a release
        is not looked for)."""
        held = []           # [lock, line, whose end lets it go (None: the function's)]

        def edge(taken, where):
            mine = [h for h in held if h[0] == taken]
            if not mine:
                for lock, line, _ in held:
                    self.edges[lock, taken].append(f"{f.name}:{line}{where}")
            elif taken in self.plain and mine[0][2] is not None:        # it waits for itself
                self.edges[taken, taken].append(f"{f.name}:{mine[0][1]}{where}")

        def visit(n, stacks):
            if isinstance(n, FUNCS + (ast.Lambda, ast.ClassDef)):
                return
            if isinstance(n, (ast.With, ast.AsyncWith)):
                stacks = dict(stacks)
                for i in n.items:
                    visit(i.context_expr, stacks)
                    for x in self._locks_in(i.context_expr, f):
                        edge(x, "" if held and held[-1][2] is n else f" > :{n.lineno}")
                        held.append([x, n.lineno, n])
                    if isinstance(i.optional_vars, ast.Name):
                        stacks[i.optional_vars.id] = n
                for b in n.body:
                    visit(b, stacks)
                held[:] = [h for h in held if h[2] is not n]
                return
            for c in ast.iter_child_nodes(n):
                visit(c, stacks)
            if not isinstance(n, ast.Call):
                return
            c = n.func
            if isinstance(c, ast.Attribute) and c.attr in ("acquire", "enter_context"):
                until = stacks.get(c.value.id) if c.attr == "enter_context" and isinstance(c.value, ast.Name) else None
                for x in self._locks_in(n, f):
                    edge(x, f" > :{n.lineno}")
                    held.append([x, n.lineno, until])
            elif held:
                if isinstance(c, ast.Name) and c.id in WRAPPED:
                    edge(WRAPPED[c.id], f" > :{n.lineno}")
                to = self._callee(f, n)
                for x, on in self.way[to].items() if to is not None else ():
                    if not self._not(f, to, x):
                        edge(x, f" > {to.name}@{n.lineno} > {on}")
        for b in f.body:
            visit(b, {})

    def circles(self):
        """[(the locks of one circle, its edges)]: the sets in which each can come to wait for each other."""
        after = collections.defaultdict(set)
        for a, b in self.edges:
            after[a].add(b)

        def reach(a):
            todo, seen = [a], set()
            while todo:
                new = after.get(todo.pop(), set()) - seen
                seen |= new
                todo.extend(new)
            return seen
        far = {a: reach(a) for a in list(after)}
        out, done = [], set()
        for a in sorted(far):
            if a in far[a] and a not in done:
                ring = {b for b in far[a] if a in far.get(b, ())}
                done |= ring
                out.append((sorted(ring), {k: v for k, v in self.edges.items() if set(k) <= ring}))
        return out

    def told(self, most=3):
        """The circles in words, for a person ("" when there is none)."""
        out = []
        for ring, edges in self.circles():
            out.append("circle: " + ", ".join(ring))
            for (a, b), where in sorted(edges.items(), key=lambda e: len(e[1])):
                out.append(f"  holding {a}, takes {b}: {len(where)}")
                out += ["      " + x for x in where[:most]]
        return "\n".join(out)


if __name__ == "__main__":
    print(Order(Path(sys.argv[1]).read_text()).told() or "no circle")
