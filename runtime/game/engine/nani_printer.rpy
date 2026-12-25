## Event-Driven Scene Engine — Unified Data-Driven Text Printer & Bubble Renderer
##
## Drives ALL 120 Naninovel TextPrinters from `data/printer_manifest.json`
## (auto-extracted from Unity `naninovel/textprinters/*.bundle`) combined with
## runtime `ModifyTextPrinter` parameters (`ScenePosition`, `Scale`, `Appearance`).
##
## Zero per-character hardcoded coordinates:
##   - `Content` center = `(ScenePosition[0]/100 * 1920, (1 - ScenePosition[1]/100) * 1080)`
##   - Effective scale `S` = `Scale[0]` (when provided) else prefab `content_scale[0]`
##   - `Left` / `Right` bubble image rect = `Content` rect offset by prefab `pos` and
##     expanded by prefab `size_delta`, horizontally mirrored at runtime when `flip_x=True`
##   - Text rect = `Content` rect inset by `TextPanel` `padding`, with `<size=N>` scaled by `S`.

init -1 python:
    import math as _nani_math
    import time as _nani_time

    _NANI_PRINTER_MANIFEST = None
    _NANI_PRINTER_LOWMAP = None
    _NANI_BUBBLE_KINDS = ("bubble", "q", "roar", "round")
    _NANI_BUBBLE_FADE_IN = 0.14
    _NANI_BUBBLE_FADE_OUT = 0.18

    def _nani_load_printer_manifest():
        global _NANI_PRINTER_MANIFEST, _NANI_PRINTER_LOWMAP
        if _NANI_PRINTER_MANIFEST is not None:
            return _NANI_PRINTER_MANIFEST
        try:
            with renpy.open_file("data/printer_manifest.json", encoding="utf-8") as f:
                raw = json.load(f)
            _NANI_PRINTER_MANIFEST = raw.get("printers") or {}
        except Exception as exc:
            renpy.log("[nani_printer] failed to load printer_manifest.json: {!r}".format(exc))
            _NANI_PRINTER_MANIFEST = {}
        _NANI_PRINTER_LOWMAP = {k.lower(): k for k in _NANI_PRINTER_MANIFEST}
        return _NANI_PRINTER_MANIFEST

    def nani_get_printer_meta(pid):
        """Resolve a printer ID (exact, case-insensitive, or numbered alias -> _1)."""
        if not pid:
            return None, None
        man = _nani_load_printer_manifest()
        key = str(pid).strip()
        if key in man:
            return key, man[key]
        low = key.lower()
        if _NANI_PRINTER_LOWMAP and low in _NANI_PRINTER_LOWMAP:
            rk = _NANI_PRINTER_LOWMAP[low]
            return rk, man[rk]
        # Numbered alias fallback, e.g. Bubble_A_3 -> Bubble_A_1
        cand = re.sub(r"(_)(\d+)(_|$)", r"\g<1>1\g<3>", low)
        if cand != low and _NANI_PRINTER_LOWMAP and cand in _NANI_PRINTER_LOWMAP:
            rk = _NANI_PRINTER_LOWMAP[cand]
            return rk, man[rk]
        return None, None

    def _nani_parse_rich_text(raw_text, default_fs):
        """Extract `<size=N>` override and strip Unity rich-text tags for clean Ren'Py display."""
        t = str(raw_text or "")
        fs = float(default_fs or 50.0)
        m = re.search(r"<size\s*=\s*([0-9.]+)\s*>", t, flags=re.IGNORECASE)
        if m:
            try:
                fs = float(m.group(1))
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_printer._nani_parse_rich_text: {!r}".format(_nani_error))
        # Strip Unity rich-text tags while preserving inner text & newlines
        clean = re.sub(r"</?(?:size|color|b|i|material|quad)[^>]*>", "", t, flags=re.IGNORECASE)
        clean = clean.replace("\\n", "\n").strip()
        return clean, fs

    def _nani_estimate_lines(plain_text, max_w_unity, fs_unity):
        """Estimate wrapped line count in Unity canvas units for CJK/ASCII mixed text."""
        if not plain_text:
            return 1
        max_w = max(fs_unity * 2.0, float(max_w_unity))
        total_lines = 0
        for para in plain_text.split("\n"):
            if not para:
                total_lines += 1
                continue
            cur_w = 0.0
            lines = 1
            for ch in para:
                cw = fs_unity * (0.55 if ord(ch) < 128 else 1.0)
                if cur_w > 0.0 and cur_w + cw > max_w:
                    lines += 1
                    cur_w = cw
                else:
                    cur_w += cw
            total_lines += lines
        return max(1, min(6, total_lines))

    def _nani_fade_remove_bubbles(pids):
        cur = dict(getattr(store, "nani_bubbles", None) or {})
        fading = list(getattr(store, "nani_bubbles_fading", None) or [])
        now = _nani_time.time()
        changed = False
        for pid in list(pids):
            if pid in cur:
                ent = cur.pop(pid)
                geom = nani_compute_bubble_geom(pid, ent)
                if geom:
                    fading.append({"pid": pid, "geom": geom, "started": now})
                changed = True
        if changed:
            store.nani_bubbles = cur
            store.nani_bubbles_fading = fading

    def nani_bubble_alpha(entry):
        now = _nani_time.time()
        dt = now - float(entry.get("shown_at", now))
        if dt >= _NANI_BUBBLE_FADE_IN:
            return 1.0
        return max(0.0, min(1.0, dt / _NANI_BUBBLE_FADE_IN))

    def nani_fading_alpha(fentry):
        now = _nani_time.time()
        dt = now - float(fentry.get("started", now))
        if dt >= _NANI_BUBBLE_FADE_OUT:
            return 0.0
        return max(0.0, 1.0 - dt / _NANI_BUBBLE_FADE_OUT)

    def nani_bubbles_animating():
        now = _nani_time.time()
        for ent in (getattr(store, "nani_bubbles", None) or {}).values():
            if now - float(ent.get("shown_at", 0.0)) < _NANI_BUBBLE_FADE_IN:
                return True
        for fe in (getattr(store, "nani_bubbles_fading", None) or ()):
            if now - float(fe.get("started", 0.0)) < _NANI_BUBBLE_FADE_OUT:
                return True
        return False

    def nani_bubbles_tick():
        now = _nani_time.time()
        fading = getattr(store, "nani_bubbles_fading", None) or []
        store.nani_bubbles_fading = [f for f in fading if now - float(f.get("started", 0.0)) < _NANI_BUBBLE_FADE_OUT]
        renpy.restart_interaction()

    def nani_compute_bubble_geom(pid, entry):
        """Compute screen-space bubble geometry dict directly from printer_manifest.json."""
        _, meta = nani_get_printer_meta(pid)
        if not meta or meta.get("kind") not in _NANI_BUBBLE_KINDS:
            return None
        apps = meta.get("appearances") or {}
        if not apps:
            return None

        req_app = str(entry.get("app") or "").strip()
        app_info = apps.get(req_app)
        if not app_info:
            # Case-insensitive or first available appearance
            for k, v in apps.items():
                if k.lower() == req_app.lower():
                    app_info = v
                    break
        if not app_info:
            app_info = apps.get("Left") or apps.get("Right") or next(iter(apps.values()))

        img_file = app_info.get("file")
        if not img_file:
            return None

        pos = entry.get("pos")
        xp, yp = 50.0, 60.0
        if isinstance(pos, _PY_LIST) and len(pos) >= 2 and pos[0] is not None and pos[1] is not None:
            xp, yp = float(pos[0]), float(pos[1])
        cx = xp / 100.0 * float(config.screen_width)
        cy = (1.0 - yp / 100.0) * float(config.screen_height)

        cscale = meta.get("content_scale") or [0.8, 0.8]
        s_default = float(cscale[0]) if isinstance(cscale, _PY_LIST) and len(cscale) >= 1 else 0.8
        raw_scale = entry.get("scale")
        S = float(raw_scale) if (raw_scale is not None and float(raw_scale) > 0.05) else s_default
        S = max(0.35, min(1.35, S))

        cw = float(meta.get("content_width") or 650.0)
        pad = meta.get("padding") or [50, 50, 50, 70]
        pad_l, pad_r, pad_t, pad_b = float(pad[0]), float(pad[1]), float(pad[2]), float(pad[3])

        plain_text, fs_u = _nani_parse_rich_text(entry.get("text", ""), meta.get("font_size", 50))
        if entry.get("raw_fs"):
            try:
                fs_u = float(entry["raw_fs"])
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_printer.nani_compute_bubble_geom: {!r}".format(_nani_error))
        text_w_u = max(120.0, cw - pad_l - pad_r)
        n_lines = _nani_estimate_lines(plain_text, text_w_u, fs_u)
        text_h_u = n_lines * fs_u * 1.28

        nsize = app_info.get("native_size") or [580, 192]
        nw, nh = float(nsize[0]), float(nsize[1])
        kind = meta.get("kind") or "bubble"

        # Compute Unity Content height (respecting natural sprite minimum height)
        if kind == "q":
            min_ch = max(140.0, nh * 0.85)
        elif kind == "roar":
            min_ch = max(190.0, nh * 0.80)
        elif kind == "round":
            min_ch = max(150.0, nh * 0.90)
        else:
            min_ch = 155.0
        ch = max(min_ch, text_h_u + pad_t + pad_b)

        apos = app_info.get("pos") or [0.0, 0.0]
        sd = app_info.get("size_delta") or [0.0, 0.0]
        ax, ay = float(apos[0]), float(apos[1])
        sdx, sdy = float(sd[0]), float(sd[1])

        imgw = max(80.0, (cw + sdx) * S)
        imgh = max(60.0, (ch + sdy) * S)
        # Avatar bubbles (`kind == "q"`) have the character portrait baked into the sprite;
        # preserve native aspect ratio so the face is never vertically squashed.
        if kind == "q" and nw > 1.0 and nh > 1.0:
            imgh = max(imgh, imgw * (nh / nw))
        img_cx = cx + ax * S
        img_cy = cy - ay * S
        imgx = img_cx - imgw * 0.5
        imgy = img_cy - imgh * 0.5

        align = str(meta.get("align") or "center")
        tw = max(80.0, text_w_u * S)
        if align == "left":
            tx = cx - (cw * 0.5 - pad_l) * S
            xanc = 0.0
            talign = 0.0
        elif align == "right":
            tx = cx + (cw * 0.5 - pad_r) * S
            xanc = 1.0
            talign = 1.0
        else:
            tx = cx + (pad_l - pad_r) * 0.5 * S
            xanc = 0.5
            talign = 0.5
        ty = cy + (pad_t - pad_b) * 0.5 * S

        # Clamp bubble cleanly inside 1920x1080 viewport without shifting text relative to bubble
        dx = 0.0
        if imgx < 16.0:
            dx = 16.0 - imgx
        elif imgx + imgw > (config.screen_width - 16.0):
            dx = (config.screen_width - 16.0) - (imgx + imgw)
        dy = 0.0
        if imgy < 16.0:
            dy = 16.0 - imgy
        elif imgy + imgh > (config.screen_height - 60.0):
            dy = (config.screen_height - 60.0) - (imgy + imgh)
        imgx += dx
        tx += dx
        imgy += dy
        ty += dy

        fs_px = max(20, min(68, int(round(fs_u * S))))
        bold = bool(meta.get("bold", False)) or bool(entry.get("raw_bold", False)) or (kind in ("roar", "round"))
        color = str(meta.get("color") or "#1f1f1f")

        return {
            "file": img_file,
            "flip_x": bool(app_info.get("flip_x", False)),
            "x": int(round(imgx)),
            "y": int(round(imgy)),
            "w": int(round(imgw)),
            "h": int(round(imgh)),
            "tx": int(round(tx)),
            "ty": int(round(ty)),
            "tw": int(round(tw)),
            "xanc": xanc,
            "talign": talign,
            "fs": fs_px,
            "bold": bold,
            "color": color,
            "kind": kind,
            "text": plain_text,
        }

    def _nani_handle_printer(params, ev_id, line):
        id_app = params.get("IdAndAppearance")
        printer_id = params.get("Id")
        appearance = params.get("Appearance")
        if isinstance(id_app, _PY_DICT):
            if not printer_id:
                printer_id = id_app.get("name")
            if not appearance:
                appearance = id_app.get("value")
        pid = str(printer_id or "").strip()
        app = str(appearance or "").strip()
        if not pid:
            return True

        rk, meta = nani_get_printer_meta(pid)
        if not meta:
            nani_warn("UNMAPPED_PRINTER", ev_id, pid)

        # Persist per-printer runtime ScenePosition / Scale / Appearance (copy-on-write)
        pstate = dict(getattr(store, "nani_printer_state", None) or {})
        st = dict(pstate.get(pid) or {})
        pos = params.get("ScenePosition")
        if isinstance(pos, _PY_LIST) and len(pos) >= 2 and pos[0] is not None and pos[1] is not None:
            try:
                st["pos"] = [float(pos[0]), float(pos[1])]
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_printer._nani_handle_printer: {!r}".format(_nani_error))
        scale = params.get("Scale")
        if isinstance(scale, _PY_LIST) and len(scale) >= 1 and scale[0] is not None:
            try:
                st["scale"] = float(scale[0])
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_printer._nani_handle_printer: {!r}".format(_nani_error))
        if app:
            st["app"] = app
        pstate[pid] = st
        store.nani_printer_state = pstate
        store.current_printer = pid

        # Determine whether to hide other printers (Naninovel default HideOther=true)
        hide_other = params.get("HideOther", True)
        if isinstance(hide_other, int):
            hide_other = bool(hide_other)

        kind = (meta or {}).get("kind", "narr")
        if kind in _NANI_BUBBLE_KINDS:
            # Clear legacy bubble_slots if any
            if getattr(store, "bubble_slots", None):
                store.bubble_slots = {}
            cur_b = getattr(store, "nani_bubbles", None) or {}
            if hide_other and kind != "round":
                to_rem = {k for k in cur_b if k != pid}
                if to_rem:
                    _nani_fade_remove_bubbles(to_rem)
            elif kind == "round":
                to_rem = {k for k in cur_b if (nani_get_printer_meta(k)[1] or {}).get("kind") != "round"}
                if to_rem:
                    _nani_fade_remove_bubbles(to_rem)
            store.say_slot = "nani_bubble"
        else:
            cur_b = getattr(store, "nani_bubbles", None) or {}
            if cur_b:
                _nani_fade_remove_bubbles(set(cur_b))
            if getattr(store, "bubble_slots", None):
                store.bubble_slots = {}
            store.say_slot = "narr"
        return True

    def _nani_handle_hide_printer(params, ev_id, line):
        pid = params.get("PrinterId")
        cur_b = getattr(store, "nani_bubbles", None) or {}
        if isinstance(pid, str) and pid.strip():
            _nani_fade_remove_bubbles({pid.strip()})
        elif store.current_printer in cur_b:
            _nani_fade_remove_bubbles({store.current_printer})
        elif cur_b:
            _nani_fade_remove_bubbles(set(cur_b))
        if not (getattr(store, "nani_bubbles", None) or {}):
            store.say_slot = "narr"
        if hasattr(store, "hide_printer"):
            store.hide_printer()
        return True

    def _nani_handle_reset_text(params, ev_id, line):
        cur_b = getattr(store, "nani_bubbles", None) or {}
        if cur_b:
            _nani_fade_remove_bubbles(set(cur_b))
        store.say_slot = "narr"
        if hasattr(store, "reset_text"):
            store.reset_text()
        return True

    def _nani_print_text_hook(params, ev_id, line, text, author):
        pid = params.get("PrinterId")
        active_pid = pid.strip() if isinstance(pid, str) and pid.strip() else str(getattr(store, "current_printer", "") or "")
        if not active_pid:
            return
        _, meta = nani_get_printer_meta(active_pid)
        if not meta or meta.get("kind") not in _NANI_BUBBLE_KINDS:
            store.say_slot = "narr"
            return

        pstate = (getattr(store, "nani_printer_state", None) or {}).get(active_pid) or {}
        now = _nani_time.time()
        cur_b = dict(getattr(store, "nani_bubbles", None) or {})
        old = cur_b.get(active_pid)
        shown_at = old.get("shown_at", now) if old else now
        # Recover Unity rich-text `<size=N>` / `<b>` from raw event params (portkit strips tags in .rpy).
        raw_t = params.get("Text")
        if isinstance(raw_t, _PY_DICT):
            raw_t = raw_t.get("expr") or ""
        raw_s = str(raw_t or "")
        raw_fs = None
        m_sz = re.search(r"<size\s*=\s*([0-9.]+)\s*>", raw_s, flags=re.IGNORECASE)
        if m_sz:
            try:
                raw_fs = float(m_sz.group(1))
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_printer._nani_print_text_hook: {!r}".format(_nani_error))
                raw_fs = None
        raw_bold = bool(re.search(r"<b>", raw_s, flags=re.IGNORECASE))
        cur_b[active_pid] = {
            "text": text,
            "author": author or "",
            "shown_at": shown_at,
            "pos": pstate.get("pos"),
            "scale": pstate.get("scale"),
            "app": pstate.get("app"),
            "raw_fs": raw_fs,
            "raw_bold": raw_bold,
        }
        store.nani_bubbles = cur_b
        store.say_slot = "nani_bubble"
        if not renpy.get_screen("bubble_layer"):
            renpy.show_screen("bubble_layer")

    nani_register("ModifyTextPrinter", _nani_handle_printer)
    nani_register("HidePrinter", _nani_handle_hide_printer)
    nani_register("ResetText", _nani_handle_reset_text)
    nani_register("_PrintTextHook", _nani_print_text_hook)
