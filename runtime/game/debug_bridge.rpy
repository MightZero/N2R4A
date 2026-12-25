## N2R4A Ren'Py QA State Export & Debug Jump Bridge
##
## Exports live Ren'Py actor / camera / printer state as JSON so `n2r4a qa diff`
## can compare exact numeric transforms alongside Unity QA Bridge `/state`.

init -1 python:
    import json as _qa_json
    import os as _qa_os

    def n2r4a_export_live_state(out_path=None):
        """Serialize active Ren'Py scene state to JSON (matches N2R4A QA Bridge schema)."""
        cam = getattr(store, "nani_cam", None) or {"x": 0.0, "y": 0.0, "zoom": 0.0, "roll": 0.0}
        main_bg = getattr(store, "nani_main_bg", None)
        actors = getattr(store, "nani_actors", None) or {}
        bubbles = getattr(store, "nani_bubbles", None) or {}

        bgs = []
        if main_bg and isinstance(main_bg, (list, tuple)) and len(main_bg) >= 2:
            bgs.append({
                "id": "MainBackground",
                "file": main_bg[0],
                "meta": main_bg[1] if isinstance(main_bg[1], dict) else {},
            })

        chars = []
        for aid, st in actors.items():
            if not isinstance(st, dict) or not st.get("visible", False):
                continue
            if st.get("kind") in ("bg_overlay", "overlay"):
                bgs.append({"id": aid, "file": st.get("file") or st.get("video"), "zorder": st.get("zorder")})
                continue
            chars.append({
                "id": aid,
                "kind": st.get("kind"),
                "appearance": st.get("appearance") or st.get("file") or "",
                "screen_x": st.get("screen_x"),
                "screen_y": st.get("screen_y"),
                "zoom": st.get("zoom"),
                "zorder": st.get("zorder"),
                "tint": st.get("tint"),
                "look": st.get("look"),
            })

        payload = {
            "event_id": getattr(store, "n2r4a_frame_event", None),
            "ok": True,
            "engine": "renpy",
            "camera": cam,
            "backgrounds": bgs,
            "characters": chars,
            "bubbles": {k: {"text": v.get("text", ""), "pos": v.get("pos"), "scale": v.get("scale")} for k, v in bubbles.items() if isinstance(v, dict)},
            "warnings": list(getattr(store, "nani_warnings", None) or []),
        }
        if out_path:
            d = _qa_os.path.dirname(out_path)
            if d and not _qa_os.path.exists(d):
                _qa_os.makedirs(d)
            with open(out_path, "w", encoding="utf-8") as f:
                _qa_json.dump(payload, f, ensure_ascii=False, indent=2)
        return payload

    def n2r4a_replay_frame(target, from_line=0):
        # Linear visual replay deliberately skips choices, UI, audio and persistent changes.
        nani_reset_state()
        store.n2r4a_frame_event = target
        store.nani_warn_on_screen = False
        store.n2r4a_replaying = True
        renpy.hide_screen("nani_controls")
        table = nani_load_script(target.split(":")[0])
        keys = sorted(table, key=lambda k: int(k.rsplit(":E", 1)[1]))
        keys = keys[:keys.index(target)+1]
        start = 0
        for i, key in enumerate(keys):
            ev = table[key]
            if ev["cls"] == "ModifyBackground" and ((ev.get("params") or {}).get("Id") or "MainBackground") == "MainBackground":
                start = i
        visual = ("ModifyBackground", "ModifyCharacter", "AnimateActor", "HideActors", "ShowActors",
                  "HideAllActors", "HideAllCharacters", "ModifyCamera", "Spawn", "DestroySpawned",
                  "DestroyAllSpawned", "ModifyTextPrinter", "ResetText", "HidePrinter")
        original = renpy.with_statement, renpy.pause
        try:
            renpy.with_statement = renpy.pause = lambda *args, **kwargs: None
            if from_line:
                start_index = next(i for i, key in enumerate(keys) if table[key]["line"] >= from_line)
            else:
                start_index = max(0, start-30)
            for key in keys[start_index:]:
                ev = table[key]
                params = ev.get("params") or {}
                if ev["cls"] in visual:
                    nani(key)
                elif key == target and ev["cls"] == "PrintText":
                    text = params.get("Text") or ""
                    if isinstance(text, _PY_DICT):
                        text = text.get("expr") or ""
                    text = re.sub(r"\{([^\W\d]\w*)\}", r"[\1]", str(text))
                    text = re.sub(r"<[^>]+>", "", text)
                    nani_say(key, params.get("AuthorId"), text)
                    if store.say_slot != "nani_bubble" or not store.nani_bubbles:
                        renpy.show_screen("say", who=store.nani_say_author or None, what=text)
        finally:
            renpy.with_statement, renpy.pause = original
