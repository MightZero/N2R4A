## Event-Driven Scene Engine — System UI, Unlocks & Game-Specific Hook Registry
##
## Game-specific UI prefabs and custom Naninovel commands MUST be registered in
## `game/adapter/game_adapter.rpy` via `nani_register_ui_handler()` and
## `nani_register_custom_cmd()` instead of modifying this core module.

init -1 python:
    if persistent.nani_unlocked is None:
        persistent.nani_unlocked = []
    if persistent.nani_achievements is None:
        persistent.nani_achievements = []

    _NANI_UI_HANDLERS = {}
    _NANI_KNOWN_UI = {"PauseUI", "TitleUI", "LoadingUI"}

    def nani_register_ui_handler(ui_name, handler):
        """Register a game-specific ShowUI handler (called from adapter/game_adapter.rpy)."""
        key = str(ui_name or "").strip()
        if key:
            _NANI_UI_HANDLERS[key] = handler
            _NANI_KNOWN_UI.add(key)

    def nani_register_custom_cmd(cmd_name, handler):
        """Register a game-specific Naninovel command (called from adapter/game_adapter.rpy)."""
        nani_register(str(cmd_name), handler)

    def IsUnlocked(item_id):
        """Standard Naninovel expression function checking persistent unlockables."""
        return str(item_id) in (persistent.nani_unlocked or [])

    def _nani_handle_unlock(params, ev_id, line):
        cid = params.get("Id")
        if not cid:
            return False
        cur = set(persistent.nani_unlocked or [])
        cur.add(str(cid))
        persistent.nani_unlocked = sorted(cur)
        return True

    def _nani_handle_lock(params, ev_id, line):
        key = params.get("Id")
        if not isinstance(key, str) or not key.strip():
            return False
        unlocked = persistent.nani_unlocked or []
        persistent.nani_unlocked = [] if key == "*" else [v for v in unlocked if v != key]
        return True

    def _nani_handle_show_ui(params, ev_id, line):
        names = params.get("UINames") or []
        if not isinstance(names, _PY_LIST):
            names = [names]
        cur = tuple(store.nani_active_ui or ())
        for nm in names:
            s = str(nm or "").strip()
            if s and s not in cur:
                cur = cur + (s,)
        store.nani_active_ui = cur
        for nm in names:
            s = str(nm or "").strip()
            if not s:
                nani_warn("EMPTY_UI_NAME", ev_id, repr(nm))
                continue
            handler = _NANI_UI_HANDLERS.get(s)
            if handler is not None:
                store.nani_active_ui = tuple(x for x in (store.nani_active_ui or ()) if x != s)
                if not handler(params, ev_id, line):
                    nani_warn("UI_HANDLER_FAILED", ev_id, s)
            elif s not in _NANI_KNOWN_UI:
                nani_warn("UNIMPLEMENTED_UI", ev_id, s)
        return True

    def _nani_handle_hide_ui(params, ev_id, line):
        names = params.get("UINames") or []
        if not isinstance(names, _PY_LIST):
            names = [names]
        hide_set = {str(n).strip() for n in names if n}
        store.nani_active_ui = tuple(x for x in (store.nani_active_ui or ()) if x not in hide_set)
        return True

    def _nani_handle_toast(params, ev_id, line):
        msg = params.get("Text") or params.get("Content") or ""
        if msg:
            renpy.notify(str(msg))
        return True

    def _nani_handle_process_input(params, ev_id, line):
        store.nani_input_enabled = bool(params.get("InputEnabled", True))
        return True

    def _nani_handle_skip_input(params, ev_id, line):
        store.nani_skip_enabled = bool(params.get("Enable", True))
        return True

    def _nani_handle_input_var(params, ev_id, line):
        var_name = str(params.get("VariableName") or "").strip()
        handler = _NANI_UI_HANDLERS.get("__input_var__:" + var_name)
        if handler is not None:
            handler(params, ev_id, line)
        elif renpy.has_screen("nani_input_var"):
            val = renpy.call_screen("nani_input_var", var_name=var_name)
            if val is not None and var_name:
                setattr(store, var_name, val)
        else:
            if var_name and var_name.isidentifier():
                current = str(getattr(store, var_name, "") or "")
                setattr(store, var_name, renpy.input(var_name, default=current).strip() or current)
            else:
                nani_warn("UNIMPLEMENTED_UI", ev_id, "InputCustomVariable:" + var_name)
        return True

    def nani_local_achievement(params, ev_id, line):
        ach_id = str(params.get("AchievementId") or "").strip()
        if ach_id:
            cur = set(persistent.nani_achievements or [])
            cur.add(ach_id)
            persistent.nani_achievements = sorted(cur)
        return True

    def _nani_wait(params, ev_id, line):
        renpy.pause()
        return True

    nani_register("Wait", _nani_wait)
    nani_register("Lock", _nani_handle_lock)
    nani_register("Unlock", _nani_handle_unlock)
    nani_register("ShowUI", _nani_handle_show_ui)
    nani_register("HideUI", _nani_handle_hide_ui)
    nani_register("ShowToastUI", _nani_handle_toast)
    nani_register("ProcessInput", _nani_handle_process_input)
    nani_register("SkipInput", _nani_handle_skip_input)
    nani_register("InputCustomVariable", _nani_handle_input_var)
    nani_register("ClearChoiceHandler", lambda p, eid, line: True)
    nani_register("Skip", lambda p, eid, line: True)
    nani_register("AppendLineBreak", lambda p, eid, line: True)
