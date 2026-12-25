## Event-Driven Scene Engine — Stateful Camera (`ModifyCamera`)
##
## Drives Ren'Py's `master` layer via `camera`, leaving HUD/bubbles/dialogue
## screens unaffected.
##
## Naninovel -> Ren'Py conversion (verified against the original):
##   M = 1.0 / max(0.05, 1.0 - zoom)
##   1 world unit = 100 px
##   xoffset = -x * 100.0 * M
##   yoffset =  y * 100.0 * M

init -1 python:
    _NANI_EASINGS = {
        "linear": "linear",
        "smoothstep": "smoothstep",
        "easeinquad": "easein_quad",
        "easeoutquad": "easeout_quad",
        "easeinoutquad": "ease_quad",
        "easeincubic": "easein_cubic",
        "easeoutcubic": "easeout_cubic",
        "easeinoutcubic": "ease_cubic",
        "easeinsine": "easein_cubic",
        "easeoutsine": "easeout_cubic",
        "easeinoutsine": "ease",
        "spring": "spring",
        "easeinback": "easein_back",
        "easeinbounce": "easein_bounce",
    }

    def _nani_ease_val(u, easing):
        u = max(0.0, min(1.0, float(u)))
        e = str(easing or "smoothstep").lower()
        if e == "linear":
            return u
        if e == "spring":
            c4 = (2.0 * math.pi) / 3.0
            if u == 0.0 or u == 1.0:
                return u
            return pow(2.0, -7.0 * u) * math.sin((u * 8.0 - 0.75) * c4) + 1.0
        if e == "easein_back":
            c1 = 1.70158
            c3 = c1 + 1.0
            return c3 * u * u * u - c1 * u * u
        if e == "easein_bounce":
            def _out_b(x):
                n1, d1 = 7.5625, 2.75
                if x < 1.0 / d1:
                    return n1 * x * x
                if x < 2.0 / d1:
                    x -= 1.5 / d1
                    return n1 * x * x + 0.75
                if x < 2.5 / d1:
                    x -= 2.25 / d1
                    return n1 * x * x + 0.9375
                x -= 2.625 / d1
                return n1 * x * x + 0.984375
            return 1.0 - _out_b(1.0 - u)
        # Default smoothstep
        return u * u * (3.0 - 2.0 * u)

    def _nani_warper(name):
        if not name or not isinstance(name, str):
            return "smoothstep"
        return _NANI_EASINGS.get(name.strip().lower(), "smoothstep")

    def _nani_cover_min_mag(x, y, pad_x=0.0, pad_y=0.0):
        """Minimum magnification so the active background covers 1920x1080 at offset (x, y) plus shake bleed."""
        ax = abs(float(x or 0.0)) * 100.0 + abs(float(pad_x or 0.0))
        ay = abs(float(y or 0.0)) * 100.0 + abs(float(pad_y or 0.0))
        if ax < 0.5 and ay < 0.5:
            return 1.0
        main_bg = getattr(store, "nani_main_bg", None)
        half_w = (config.screen_width * 0.5)
        half_h = (config.screen_height * 0.5)
        if main_bg and isinstance(main_bg, _PY_LIST) and len(main_bg) >= 2 and isinstance(main_bg[1], _PY_DICT):
            meta = main_bg[1]
            bg_sc = 1.0
            try:
                bg_sc = float(meta.get("scale", 1.0) or 1.0)
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_camera._nani_cover_min_mag: {!r}".format(_nani_error))
                bg_sc = 1.0
            sz = meta.get("size")
            if isinstance(sz, _PY_LIST) and len(sz) >= 2:
                try:
                    w, h = float(sz[0]), float(sz[1])
                    if w > 0 and h > 0:
                        half_w = max((config.screen_width * 0.5), w * 0.5 * bg_sc)
                        half_h = max((config.screen_height * 0.5), h * 0.5 * bg_sc)
                except Exception as _nani_error:
                    renpy.log("[NANI_WARN] nani_camera._nani_cover_min_mag: {!r}".format(_nani_error))
            elif meta.get("wide", False):
                wide_hw = float(_nani_load_actor_rules().get("wide_bg_half_width", (config.screen_width * 0.5))) if hasattr(store, "_nani_load_actor_rules") else (config.screen_width * 0.5)
                half_w = max((config.screen_width * 0.5), wide_hw * bg_sc)
                half_h = max((config.screen_height * 0.5), (config.screen_height * 0.5) * bg_sc)
            else:
                half_w = max((config.screen_width * 0.5), (config.screen_width * 0.5) * bg_sc)
                half_h = max((config.screen_height * 0.5), (config.screen_height * 0.5) * bg_sc)
        m_req = 1.0
        if ax > 0.5:
            denom_x = max(120.0, half_w - ax)
            m_req = max(m_req, (config.screen_width * 0.5) / denom_x)
        if ay > 0.5:
            denom_y = max(120.0, half_h - ay)
            m_req = max(m_req, (config.screen_height * 0.5) / denom_y)
        return min(1.6, m_req)

    def _nani_bg_bounds():
        """Return (left, right, top, bottom) of active MainBackground relative to screen center."""
        half_w = (config.screen_width * 0.5)
        half_h = (config.screen_height * 0.5)
        bg_ox = 0.0
        bg_oy = 0.0
        main_bg = getattr(store, "nani_main_bg", None)
        if main_bg and isinstance(main_bg, _PY_LIST) and len(main_bg) >= 2 and isinstance(main_bg[1], _PY_DICT):
            meta = main_bg[1]
            bg_sc = 1.0
            try:
                bg_sc = float(meta.get("scale", 1.0) or 1.0)
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_camera._nani_bg_bounds: {!r}".format(_nani_error))
                bg_sc = 1.0
            sz = meta.get("size")
            if isinstance(sz, _PY_LIST) and len(sz) >= 2:
                try:
                    w, h = float(sz[0]), float(sz[1])
                    if w > 0 and h > 0:
                        half_w = max((config.screen_width * 0.5), w * 0.5 * bg_sc)
                        half_h = max((config.screen_height * 0.5), h * 0.5 * bg_sc)
                except Exception as _nani_error:
                    renpy.log("[NANI_WARN] nani_camera._nani_bg_bounds: {!r}".format(_nani_error))
            elif meta.get("wide", False):
                wide_hw = float(_nani_load_actor_rules().get("wide_bg_half_width", (config.screen_width * 0.5))) if hasattr(store, "_nani_load_actor_rules") else (config.screen_width * 0.5)
                half_w = max((config.screen_width * 0.5), wide_hw * bg_sc)
                half_h = max((config.screen_height * 0.5), (config.screen_height * 0.5) * bg_sc)
            else:
                half_w = max((config.screen_width * 0.5), (config.screen_width * 0.5) * bg_sc)
                half_h = max((config.screen_height * 0.5), (config.screen_height * 0.5) * bg_sc)
            off = meta.get("offset")
            if isinstance(off, _PY_LIST) and len(off) >= 2:
                try:
                    bg_ox = float(off[0] or 0.0)
                    bg_oy = float(off[1] or 0.0)
                except Exception as _nani_error:
                    renpy.log("[NANI_WARN] nani_camera._nani_bg_bounds: {!r}".format(_nani_error))
        return (bg_ox - half_w, bg_ox + half_w, bg_oy - half_h, bg_oy + half_h)

    def _nani_bg_half_extents():
        left, right, top, bottom = _nani_bg_bounds()
        return (right - left) * 0.5, (bottom - top) * 0.5

    def _nani_cam_coords(x, y, zoom):
        z = float(zoom or 0.0)
        m = 1.0 / max(0.05, 1.0 - z)
        left, right, top, bottom = _nani_bg_bounds()
        ox = -float(x or 0.0) * 100.0 * m
        oy = float(y or 0.0) * 100.0 * m
        # Hard mathematical clamp accounting for MainBackground ScenePosition offset.
        # Keep zoomed background edges covering [-960, +960] x [-540, +540].
        min_ox = (config.screen_width * 0.5) - m * right
        max_ox = -(config.screen_width * 0.5) - m * left
        if min_ox <= max_ox:
            ox = max(min_ox, min(max_ox, ox))
        else:
            ox = (min_ox + max_ox) * 0.5
        min_oy = (config.screen_height * 0.5) - m * bottom
        max_oy = -(config.screen_height * 0.5) - m * top
        if min_oy <= max_oy:
            oy = max(min_oy, min(max_oy, oy))
        else:
            oy = (min_oy + max_oy) * 0.5
        return m, ox, oy

    def _nani_float(val, default):
        if isinstance(val, (int, float)):
            return float(val)
        if isinstance(val, str):
            try:
                return float(val)
            except ValueError as _nani_error:
                renpy.log("[NANI_WARN] nani_camera._nani_float: {!r}".format(_nani_error))
                return default
        return default

    class _NaniCamFunc(object):
        """Top-level picklable camera interpolation callback for Save/Load."""
        pm = 1.0
        px = 0.0
        py = 0.0
        pr = 0.0
        nm = 1.0
        nx = 0.0
        ny = 0.0
        nr = 0.0
        dur = 0.0
        use_smooth = True
        easing = "smoothstep"

        def __init__(self, pm, px, py, pr, nm, nx, ny, nr, dur, use_smooth, easing="smoothstep"):
            self.pm, self.px, self.py, self.pr = pm, px, py, pr
            self.nm, self.nx, self.ny, self.nr = nm, nx, ny, nr
            self.dur = dur
            self.use_smooth = use_smooth
            self.easing = easing

        def __call__(self, trans, st, at):
            raw_u = 1.0 if self.dur <= 0.0 else min(1.0, max(0.0, st / self.dur))
            u = _nani_ease_val(raw_u, self.easing) if self.easing else (raw_u * raw_u * (3.0 - 2.0 * raw_u) if self.use_smooth else raw_u)
            trans.xalign = 0.5
            trans.yalign = 0.5
            trans.zoom = self.pm + (self.nm - self.pm) * u
            trans.xoffset = self.px + (self.nx - self.px) * u
            trans.yoffset = self.py + (self.ny - self.py) * u
            trans.rotate = self.pr + (self.nr - self.pr) * u
            return 0.0 if st < self.dur else None

    def nani_cam_move(x=None, y=None, zoom=None, roll=None, dur=0.0, easing="smoothstep", reset=False):
        prev = dict(store.nani_cam or {"x": 0.0, "y": 0.0, "zoom": 0.0, "roll": 0.0})
        if reset:
            nxt = {"x": 0.0, "y": 0.0, "zoom": 0.0, "roll": 0.0}
        else:
            nxt = {
                "x": prev["x"] if x is None else float(x),
                "y": prev["y"] if y is None else float(y),
                "zoom": prev["zoom"] if zoom is None else float(zoom),
                "roll": prev["roll"] if roll is None else float(roll),
            }
        store.nani_cam = nxt

        pm, px, py = _nani_cam_coords(prev["x"], prev["y"], prev["zoom"])
        nm, nx, ny = _nani_cam_coords(nxt["x"], nxt["y"], nxt["zoom"])
        d = max(0.0, float(dur or 0.0))
        warper = _nani_warper(easing)

        if d <= 0.0:
            t = Transform(
                xalign=0.5, yalign=0.5,
                zoom=nm, xoffset=nx, yoffset=ny,
                rotate=nxt["roll"],
            )
        else:
            t = Transform(function=_NaniCamFunc(
                pm, px, py, prev["roll"],
                nm, nx, ny, nxt["roll"],
                d, (warper == "smoothstep"), easing=warper,
            ))

        renpy.camera_transform("master", t) if hasattr(renpy, "camera_transform") else renpy.game.context().scene_lists.set_layer_at_list("master", [t])
        return True

    class _NaniMasterShakeFunc(object):
        """Top-level picklable camera + shake composer with edge-cover bleed zoom."""
        base_m = 1.0
        base_x = 0.0
        base_y = 0.0
        base_r = 0.0
        cover_m = 1.0
        total = 0.2
        freq = 2
        amp = 16.0
        hor = True
        ver = False

        def __init__(self, base_m, base_x, base_y, base_r, cover_m, total, freq, amp, hor, ver):
            self.base_m = float(base_m)
            self.base_x = float(base_x)
            self.base_y = float(base_y)
            self.base_r = float(base_r)
            self.cover_m = float(cover_m)
            self.total = max(0.05, float(total))
            self.freq = max(1, int(freq))
            self.amp = float(amp)
            self.hor = bool(hor)
            self.ver = bool(ver)

        def __call__(self, trans, st, at):
            trans.xalign = 0.5
            trans.yalign = 0.5
            trans.rotate = self.base_r
            if st >= self.total:
                trans.zoom = self.base_m
                trans.xoffset = self.base_x
                trans.yoffset = self.base_y
                return None
            decay = 1.0 - (st / self.total)
            wave = math.sin(st / self.total * self.freq * math.pi * 2.0) * self.amp * decay
            trans.zoom = max(self.base_m, self.cover_m)
            trans.xoffset = self.base_x + (wave if self.hor else 0.0)
            trans.yoffset = self.base_y + (wave if self.ver else 0.0)
            return 0.016

    def nani_cam_shake(amp=16.0, dur=0.12, count=2, hor=True, ver=True):
        """Shake the master layer while preserving current camera state and preventing edge gaps."""
        cam = dict(store.nani_cam or {"x": 0.0, "y": 0.0, "zoom": 0.0, "roll": 0.0})
        bm, bx, by = _nani_cam_coords(cam["x"], cam["y"], cam["zoom"])
        pad_x = float(amp) if hor else 0.0
        pad_y = float(amp) if ver else 0.0
        cover_m = max(bm, _nani_cover_min_mag(cam["x"], cam["y"], pad_x=pad_x, pad_y=pad_y))
        total = max(0.05, float(count) * float(dur))
        freq = max(1, int(count))
        t = Transform(function=_NaniMasterShakeFunc(
            bm, bx, by, cam.get("roll", 0.0), cover_m, total, freq, amp, hor, ver,
        ))
        renpy.camera_transform("master", t) if hasattr(renpy, "camera_transform") else renpy.game.context().scene_lists.set_layer_at_list("master", [t])
        return True

    def nani_cam_reset(dur=0.0):
        return nani_cam_move(reset=True, dur=dur)

    def _nani_handle_modify_camera(params, ev_id, line):
        off = params.get("Offset")
        x = y = None
        if isinstance(off, _PY_LIST):
            if len(off) >= 1 and off[0] is not None:
                x = _nani_float(off[0], 0.0)
            if len(off) >= 2 and off[1] is not None:
                y = _nani_float(off[1], 0.0)
        zoom = params.get("Zoom")
        zoom_f = _nani_float(zoom, 0.0) if zoom is not None else None
        roll = params.get("Roll")
        roll_f = _nani_float(roll, 0.0) if roll is not None else None
        dur = _nani_float(params.get("Duration"), 0.0)
        easing = params.get("EasingTypeName") or "SmoothStep"
        wait = bool(params.get("Wait", False))
        reset = bool(params.get("Reset", False))
        nani_cam_move(x=x, y=y, zoom=zoom_f, roll=roll_f, dur=dur, easing=easing, reset=reset)
        if wait and dur > 0.0:
            renpy.pause(dur, hard=False)
        return True

    nani_register("ModifyCamera", _nani_handle_modify_camera)
