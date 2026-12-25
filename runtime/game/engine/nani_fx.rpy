## Event-Driven Scene Engine — FX Registry & Lifecycle (`Spawn`/`Destroy*`)
##
## Covers all 13 Spawn types observed across 50 scripts (715 calls):
##   P0 (73.7%): ShakeCharacter (299), ShakeCamera (228), ShakePrinter (3), ShakeBackground (1)
##   P1 (24.3%): Blur (82), SunShafts (62), DepthOfField (21), SunShafts_LeftTORight (9), SunHalo (2)
##   P2 ( 2.0%): Dust (3), Rain (3), Firefly (1), DigitalGlitch (1)

init -1 python:
    import math

    def _fx_bool(v, default=False):
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            low = v.strip().lower()
            if low in ("true", "1", "yes"):
                return True
            if low in ("false", "0", "no"):
                return False
        return default

    def _fx_float(v, default=0.0):
        try:
            return float(v)
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_fx._fx_float: {!r}".format(_nani_error))
            return default

    def _fx_int(v, default=1):
        try:
            return int(float(v))
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_fx._fx_int: {!r}".format(_nani_error))
            return default

    class _NaniShakeFunc(object):
        """Top-level picklable shake callback so Ren'Py Save/Load succeeds."""
        total = 0.2
        freq = 2
        amp = 16.0
        hor = True
        ver = False

        def __init__(self, total, freq, amp, hor, ver):
            self.total = total
            self.freq = freq
            self.amp = amp
            self.hor = hor
            self.ver = ver

        def __call__(self, trans, st, at):
            if st >= self.total:
                trans.xoffset = 0
                trans.yoffset = 0
                return None
            decay = 1.0 - (st / self.total)
            wave = math.sin(st / self.total * self.freq * math.pi * 2.0) * self.amp * decay
            trans.xoffset = wave if self.hor else 0
            trans.yoffset = wave if self.ver else 0
            return 0.016

    def _make_shake_transform(count=3, dur=0.12, amp=18.0, hor=True, ver=False):
        total = max(0.05, float(count) * float(dur))
        freq = max(1, int(count))
        return Transform(function=_NaniShakeFunc(total, freq, amp, hor, ver))

    def _nani_apply_fx_layers():
        fx = store.nani_fx or {}
        has_overlay = any(k in fx for k in ("SunShafts", "SunShafts_LeftTORight", "SunHalo", "Dust", "Rain", "Firefly", "DigitalGlitch"))
        if has_overlay:
            renpy.show_screen("nani_fx_layer")
        else:
            renpy.hide_screen("nani_fx_layer")

        # GPU-accelerated blur on master ONLY for global/unscoped Blur FX (never per-actor Blur).
        blur_entry = fx.get("Blur")
        if blur_entry:
            power = _fx_float(blur_entry.get("power"), 0.0)
            if power > 0.05:
                t = Transform(blur=power)
                try:
                    renpy.game.context().scene_lists.set_layer_at_list("master", [t])
                except Exception as _nani_error:
                    renpy.log("[NANI_WARN] nani_fx._nani_apply_fx_layers: {!r}".format(_nani_error))
                store._nani_had_blur = True
                return
        if getattr(store, "_nani_had_blur", False):
            # Restore current camera transform when global blur clears.
            cam = store.nani_cam or {"x": 0.0, "y": 0.0, "zoom": 0.0, "roll": 0.0}
            nani_cam_move(cam["x"], cam["y"], cam["zoom"], cam["roll"], dur=0.0)
            store._nani_had_blur = False

    def _fx_is_number(v):
        if v is None:
            return False
        if isinstance(v, (int, float)):
            return True
        try:
            float(str(v).strip())
            return True
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_fx._fx_is_number: {!r}".format(_nani_error))
            return False

    def _nani_apply_tag_blur(actor_id, blur_px):
        key = str(actor_id or "").strip()
        tag = key.lower()
        if not tag or not renpy.showing(tag):
            return
        try:
            disp = renpy.game.context().scene_lists.get_displayable_by_tag("master", tag)
            if disp is None:
                return
            ent = (getattr(store, "nani_actors", None) or {}).get(key) or {}
            bkw = dict(ent.get("base_tr_kw") or {})
            blur_val = blur_px if blur_px > 0.05 else None
            if bkw:
                # Rebuild full placement transform so Spawn Blur never wipes xpos/ypos/scale/flip/tint.
                bkw["blur"] = blur_val
                if "tint" in bkw:
                    tv = bkw.pop("tint")
                    bkw["matrixcolor"] = TintMatrix(tv) if tv else IdentityMatrix()
                tr = Transform(**bkw)
            else:
                tr = Transform(blur=blur_val)
            renpy.show(tag, what=disp, at_list=[tr])
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_fx._nani_apply_tag_blur: {!r}".format(_nani_error))

    def nani_get_actor_blur(actor_id):
        ab = getattr(store, "nani_actor_blur", None) or {}
        return _fx_float(ab.get(str(actor_id or "").strip()), 0.0)

    def nani_clear_blur(actor_id=None):
        if actor_id:
            key = str(actor_id).strip()
            ab = dict(getattr(store, "nani_actor_blur", None) or {})
            if key in ab:
                ab.pop(key, None)
                store.nani_actor_blur = ab
            return
        if getattr(store, "nani_actor_blur", None):
            store.nani_actor_blur = {}
        cur = dict(store.nani_fx or {})
        if "Blur" in cur:
            cur.pop("Blur", None)
            store.nani_fx = cur
            _nani_apply_fx_layers()

    def nani_spawn(path, raw_params=None, ev_id=""):
        if not path:
            return False
        rp = list(raw_params or [])
        name = str(path).strip()

        if name == "ShakeCamera":
            amp = _fx_float(rp[0], 0.5) * 32.0 if len(rp) > 0 and rp[0] is not None else 16.0
            dur = _fx_float(rp[1], 0.12) if len(rp) > 1 and rp[1] is not None else 0.12
            count = _fx_int(rp[2], 2) if len(rp) > 2 and rp[2] is not None else 2
            hor = _fx_bool(rp[3], True) if len(rp) > 3 and rp[3] is not None else True
            ver = _fx_bool(rp[4], True) if len(rp) > 4 and rp[4] is not None else True
            if hasattr(store, "nani_cam_shake"):
                store.nani_cam_shake(amp=amp, dur=dur, count=count, hor=hor, ver=ver)
            else:
                t = _make_shake_transform(count=count, dur=dur, amp=amp, hor=hor, ver=ver)
                renpy.game.context().scene_lists.set_layer_at_list("master", [t])
            return True

        if name == "ShakeCharacter":
            # Naninovel params: [id, count, dur, ..., hor, ver]
            actor_id = str(rp[0]).strip().lower() if len(rp) > 0 and rp[0] else ""
            count = _fx_int(rp[1], 2) if len(rp) > 1 and rp[1] is not None else 2
            dur = _fx_float(rp[2], 0.15) if len(rp) > 2 and rp[2] is not None else 0.15
            hor = _fx_bool(rp[6], True) if len(rp) > 6 and rp[6] is not None else True
            ver = _fx_bool(rp[7], False) if len(rp) > 7 and rp[7] is not None else False
            if actor_id:
                renpy.with_statement(hpunch if hor else vpunch)
            return True

        if name == "ShakeBackground":
            renpy.with_statement(vpunch)
            return True

        if name == "ShakePrinter":
            renpy.with_statement(hpunch)
            return True

        if name == "Blur":
            # Naninovel Blur params: [actorId, intensity, duration]
            # - Actor-scoped (e.g. ["ActorA", "1.5", "1"], ["ActorB", "0", "1"]): blur ONLY that actor tag.
            # - Unscoped/numeric (e.g. [None, "0.5", "1"], ["1"], None): global blur on master.
            first = rp[0] if len(rp) > 0 else None
            is_actor_target = (isinstance(first, str) and first.strip() and not _fx_is_number(first))
            if is_actor_target:
                actor_id = first.strip()
                intensity = _fx_float(rp[1], 0.5) if len(rp) > 1 and rp[1] is not None else 0.5
                blur_px = max(0.0, intensity) * 8.0
                ab = dict(getattr(store, "nani_actor_blur", None) or {})
                if blur_px > 0.05:
                    ab[actor_id] = blur_px
                else:
                    ab.pop(actor_id, None)
                store.nani_actor_blur = ab
                _nani_apply_tag_blur(actor_id, blur_px)
                return True

            # Global / background Blur fallback
            if len(rp) >= 2 and rp[1] is not None:
                intensity = _fx_float(rp[1], 0.5)
            elif len(rp) >= 1 and _fx_is_number(rp[0]):
                intensity = _fx_float(rp[0], 0.5)
            else:
                intensity = 0.5
            power = max(0.0, intensity) * 8.0
            cur = dict(store.nani_fx or {})
            if power > 0.05:
                cur["Blur"] = {"power": power, "raw": rp}
            else:
                cur.pop("Blur", None)
            store.nani_fx = cur
            _nani_apply_fx_layers()
            return True

        if name == "DepthOfField":
            cur = dict(store.nani_fx or {})
            cur["DepthOfField"] = {"raw": rp}
            store.nani_fx = cur
            _nani_apply_fx_layers()
            return True

        # Persistent overlay FX (SunShafts, SunHalo, Dust, Rain, Firefly, DigitalGlitch)
        cur = dict(store.nani_fx or {})
        cur[name] = {"raw": rp, "ev_id": ev_id}
        store.nani_fx = cur
        _nani_apply_fx_layers()
        return True

    def nani_destroy_spawned(path):
        if not path:
            return False
        name = str(path).strip()
        cur = dict(store.nani_fx or {})
        if name in cur:
            cur.pop(name, None)
            store.nani_fx = cur
            _nani_apply_fx_layers()
        return True

    def nani_destroy_all_spawned():
        if getattr(store, "nani_actor_blur", None):
            for aid in list(store.nani_actor_blur.keys()):
                _nani_apply_tag_blur(aid, 0.0)
            store.nani_actor_blur = {}
        if store.nani_fx:
            store.nani_fx = {}
            _nani_apply_fx_layers()
        return True

    nani_register("Spawn", lambda p, eid, line: nani_spawn(p.get("Path"), p.get("Params"), eid))
    nani_register("DestroySpawned", lambda p, eid, line: nani_destroy_spawned(p.get("Path")))
    nani_register("DestroyAllSpawned", lambda p, eid, line: nani_destroy_all_spawned())


## Procedural light/atmosphere overlay screen for active Spawn FX.
screen nani_fx_layer():
    zorder 40

    if "SunShafts" in nani_fx or "SunShafts_LeftTORight" in nani_fx:
        add Solid("#fff3cc1f"):
            at Transform(blend="add", alpha=0.55)
    if "SunHalo" in nani_fx:
        add Solid("#fff6d824"):
            at Transform(blend="add", alpha=0.45)
    if "Rain" in nani_fx:
        add Solid("#a8c4dc14")
    if "Dust" in nani_fx or "Firefly" in nani_fx:
        add Solid("#f7e7b810")
    if "DigitalGlitch" in nani_fx:
        add Solid("#00ffe018"):
            at Transform(blend="add", alpha=0.35)
