# Temporary QA harness, installed only while running the SDK test.
init 999 python:
    import os as _n2_os
    import collections as _n2_col
    class _N2Trace:
        chapters = []
        visits = _n2_col.Counter()
        commands = _n2_col.Counter()
        choices = 0
        said = 0
        last = ""
    def _n2_choice(items, **kwargs):
        possible = [x for t,x in items if x is not None]
        if not possible:
            raise Exception("empty menu at " + _N2Trace.last)
        _N2Trace.choices += 1
        for token in _qa_json.loads(_n2_os.environ.get("N2_PREFER","[]")):
            for t,x in items:
                if x is not None and token in t:
                    return x
        return possible[int(_n2_os.environ.get("N2_INDEX","0")) % len(possible)]
    def _n2_trace(eid):
        sid = eid.split(":")[0]
        if not _N2Trace.chapters or _N2Trace.chapters[-1] != sid:
            _N2Trace.chapters.append(sid)
            print("N2_CHAPTER", sid, _N2Trace.choices, _N2Trace.said, flush=True)
        _N2Trace.last = eid
        _N2Trace.visits[eid] += 1
        if _N2Trace.visits[eid] > 30:
            raise Exception("loop " + eid)
    def _n2_action(eid):
        _n2_trace(eid)
        ev = nani_get_event(eid)
        _N2Trace.commands[ev["cls"]] += 1
        if ev["cls"] not in ("PlayBgm", "PlaySfx", "StopBgm", "StopSfx") or _n2_os.environ.get("N2_AUDIO") == "1":
            return _n2_dispatch(eid)
        return True
    def _n2_line(eid,who,text):
        _n2_trace(eid)
        _N2Trace.said += 1
        _n2_print(eid,who,text)
        renpy.substitute(text)
    def _n2_panel(name, *args, **kwargs):
        return _n2_controls.get(name)
    def _n2_finish():
        print("N2_DONE", _qa_json.dumps(dict(chapters=_N2Trace.chapters, menus=_N2Trace.choices, dialogue=_N2Trace.said, events=len(_N2Trace.visits), last=_N2Trace.last, warnings=list(nani_warnings), answers=_n2_controls, persistent_flags={k:getattr(persistent,k,None) for k in _n2_os.environ.get("N2_PERSISTENT","").split(",") if k}, flags={k:getattr(store,k,None) for k in _n2_os.environ.get("N2_FLAGS","").split(",") if k})), flush=True)
    def _n2_install():
        global _n2_dispatch, _n2_controls, _n2_print
        _n2_print = store.nani_say
        _n2_dispatch = store.nani
        _n2_controls = _qa_json.loads(_n2_os.environ.get("N2_ANSWERS","{}"))
        store.nani = _n2_action
        store.nani_say = _n2_line
        store.menu = _n2_choice
        config.menu_actions = False
        renpy.exports.say = lambda *a, **k: None
        renpy.exports.with_statement = lambda *a, **k: None
        renpy.exports.pause = lambda *a, **k: None
        renpy.exports.input = lambda *a, **k: "QA"
        renpy.exports.call_screen = _n2_panel
        config.autosave_frequency = None
        store.nani_warn_on_screen = False

label n2_run:
    $ _n2_install()
    call expression _n2_os.environ.get("N2_ENTRY", "start")
    $ _n2_finish()
    $ renpy.quit()

testcase n2_check:
    run Jump("n2_run")
    pause 1
