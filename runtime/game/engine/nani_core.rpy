## Event-Driven Scene Engine — Core Dispatcher & State Store
## Architecture: Thin Flow `.rpy` + Data-Driven Runtime (`events_runtime/*.json`).
##
## Rollback safety rule:
##   Every state container on `store` uses copy-on-write replacement
##   (never mutate dicts/lists in place).

default nani_debug = False
default nani_warn_on_screen = True
default nani_last_event = ""
default nani_unhandled = ()
default nani_warnings = ()
default nani_cam = {"x": 0.0, "y": 0.0, "zoom": 0.0, "roll": 0.0}
default nani_fx = {}
default nani_actors = {}
default nani_char_app_override = {}
default nani_active_bg = ""
default nani_input_enabled = True
default nani_skip_enabled = True
default nani_active_ui = ()
default nani_say_author = ""
default nani_avatar = None
default nani_avatar_by_actor = {}
default nani_printer_state = {}
default nani_bubbles = {}
default nani_bubbles_fading = []

## Generic character fallback used by generated thin flow `.rpy` scripts
## when a speaker does not have a dedicated bubble printer.
define nani_char = Character("nani_say_author", dynamic=True)

init -2 python:
    import builtins as _py_builtins
    import json
    import re

    _PY_DICT = _py_builtins.dict
    _PY_LIST = (_py_builtins.list, _py_builtins.tuple)

    _NANI_HANDLERS = {}
    _NANI_SCRIPT_CACHE = {}

    def nani_register(cls_name, handler):
        """Register a handler `fn(params, ev_id, line)` for a command class."""
        _NANI_HANDLERS[cls_name] = handler

    def _nani_safe_script_file(script_id):
        s = re.sub(r"[^0-9A-Za-z_]", "_", script_id or "")
        s = re.sub(r"_+", "_", s).strip("_") or ("script_" + script_id.encode("utf8").hex() if script_id else "script")
        if s[0].isdigit():
            s = "s_" + s
        return "data/events/{}.json".format(s)

    def nani_load_script(script_id):
        """Lazily load and cache one script's compact runtime event table."""
        if script_id in _NANI_SCRIPT_CACHE:
            return _NANI_SCRIPT_CACHE[script_id]
        rel = _nani_safe_script_file(script_id)
        try:
            with renpy.open_file(rel, encoding="utf-8") as f:
                data = json.load(f)
        except Exception as exc:
            renpy.log("[nani] FAILED to load {}: {!r}".format(rel, exc))
            data = {}
        _NANI_SCRIPT_CACHE[script_id] = data
        return data

    def nani_get_event(event_id):
        if not event_id or ":" not in event_id:
            return None
        script_id = event_id.split(":", 1)[0]
        table = nani_load_script(script_id)
        return table.get(event_id)

    def nani_clear_cache():
        _NANI_SCRIPT_CACHE.clear()

    def nani_warn(category, event_id="", detail=""):
        """Record and surface a visible warning for unimplemented/unmapped commands."""
        msg = "[{}] {} {}".format(category, event_id or "-", detail or "").strip()
        renpy.log("[NANI_WARN] " + msg)
        cur = store.nani_warnings or ()
        if msg not in cur:
            store.nani_warnings = cur + (msg,)
        if getattr(store, "nani_warn_on_screen", True):
            try:
                safe_msg = msg.replace("[", "[[").replace("{", "{{")
                renpy.notify("⚠ Nani: " + safe_msg)
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_core.nani_warn: {!r}".format(_nani_error))

    def _nani_record_unhandled(cls_name, event_id):
        cur = store.nani_unhandled or ()
        entry = "{}:{}".format(cls_name, event_id)
        if entry not in cur:
            store.nani_unhandled = cur + (entry,)
        nani_warn("UNHANDLED_CMD", event_id, cls_name)

    def nani_cmd(cls_name, params=None, event_id="", line=0):
        """Execute a Naninovel command dict through the registered handler."""
        store.nani_last_event = event_id or cls_name
        fn = _NANI_HANDLERS.get(cls_name)
        if fn is None:
            _nani_record_unhandled(cls_name, event_id)
            return False
        if cls_name == "ModifyCharacter" and params and "AvatarTexturePath" in params:
            actor = (params.get("IdAndAppearance") or {}).get("name") or params.get("Id")
            if actor:
                store.nani_avatar_by_actor = dict(store.nani_avatar_by_actor, **{actor:params.get("AvatarFile")})
        handled = bool(fn(params or {}, event_id, line))
        if not handled:
            nani_warn("HANDLER_FAILED", event_id, cls_name)
        return handled

    def nani(event_id):
        """Dispatch a single event by its stable portkit ID (e.g. 'Chapter1:E0010')."""
        ev = nani_get_event(event_id)
        if ev is None:
            _nani_record_unhandled("MISSING_EVENT", event_id)
            return False
        return nani_cmd(
            ev.get("cls", ""),
            ev.get("params") or {},
            event_id=event_id,
            line=ev.get("line", 0),
        )

    def nani_say(event_id, author, text):
        """Prepare printer/bubble state before a thin flow `.rpy` say statement."""
        store.nani_last_event = event_id
        ev = nani_get_event(event_id)
        params = (ev or {}).get("params") or {}
        store.nani_avatar = store.nani_avatar_by_actor.get(params.get("AuthorId"),params.get("AvatarFile"))
        resolved_author = author
        if resolved_author is None:
            resolved_author = params.get("AuthorId")
        if isinstance(resolved_author, str) and resolved_author.strip():
            store.nani_say_author = resolved_author.strip()
        else:
            store.nani_say_author = ""
        # Delegate optional inline printer routing to nani_printer.
        printer_fn = _NANI_HANDLERS.get("_PrintTextHook")
        if printer_fn is not None:
            printer_fn(params, event_id, (ev or {}).get("line", 0), text, store.nani_say_author)

    def nani_reset_state():
        store.nani_avatar = None
        store.nani_avatar_by_actor = {}
        """Reset all engine runtime state (call when starting or jumping to a new script)."""
        stop_ambience()
        store.current_printer = ""
        store.say_slot = "narr"
        renpy.hide_screen("bubble_layer")
        store.nani_last_event = ""
        store.nani_cam = {"x": 0.0, "y": 0.0, "zoom": 0.0, "roll": 0.0}
        store.nani_fx = {}
        store.nani_actors = {}
        store.nani_char_app_override = {}
        store.nani_active_bg = ""
        store.nani_main_bg = None
        store.nani_input_enabled = True
        store.nani_skip_enabled = True
        store.nani_active_ui = ()
        store.nani_bubbles = {}
        store.nani_bubbles_fading = []
        store.nani_printer_state = {}
        store.nani_warnings = ()
        store.nani_unhandled = ()
        if hasattr(store, "bubble_slots"):
            store.bubble_slots = {}
        if hasattr(store, "bubble_fading"):
            store.bubble_fading = []
        if hasattr(store, "nani_cam_reset"):
            store.nani_cam_reset(0.0)
        store.nani_say_author = ""

        renpy.hide_screen("nani_fx_layer")
