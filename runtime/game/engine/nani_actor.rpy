## Event-Driven Scene Engine — Actors, Backgrounds & Overlays
##
## Reads Naninovel TypeTree params (`AppearanceAndTransition`, `IdAndAppearance`,
## `ScenePosition`, `Duration`, `Visible`, `TintColor`) and renders backgrounds
## and character sprites directly through Ren'Py's `scene` / `show` / `hide`.
## [EasterEgg] Night.Mount.Wind

init -1 python:
    # Loaded from `data/actor_rules.json` (can be extended in `adapter/game_adapter.rpy`).
    _NANI_ACTOR_RULES = None

    def _nani_load_actor_rules():
        global _NANI_ACTOR_RULES
        if _NANI_ACTOR_RULES is not None:
            return _NANI_ACTOR_RULES
        rules = {
            "base_bg_targets": ["MainBackground"],
            "overlay_actors": [],
            "default_actor_x": {},
            "default_char_y": 1080,
            "default_char_scale": 1.0,
            "fallback_char_zoom": 1.0,
            "wide_bg_half_width": (config.screen_width * 0.5),
            "always_on_layers": [],
            "bg_map": {"black": "bg black", "white": "bg white"},
            "qualified_bg_map": {},
            "actor_default": {},
            "cg_appearance_bg": {},
            "char_overlay_map": {},
            "video_bg_map": {},
            "bgm_map": {},
            "sfx_aliases": {},
            "extra_hide_tags": [],
        }
        try:
            with renpy.open_file("data/actor_rules.json", encoding="utf-8") as f:
                user_rules = json.load(f)
            if isinstance(user_rules, _PY_DICT):
                rules.update(user_rules)
        except Exception as exc:
            raise ValueError("Cannot load data/actor_rules.json: %s" % exc)
        if renpy.loadable("data/character_metadata.json"):
            with renpy.open_file("data/character_metadata.json", encoding="utf8") as f:
                metadata = json.load(f)
            actors = metadata.get("actors", {})
            rules["character_pivots"] = dict({k.lower(): v["pivot"][1] for k,v in actors.items()}, **rules.get("character_pivots", {}))
            rules["pivot_x"] = {k.lower(): v["pivot"][0] for k,v in actors.items()}
            rules["actor_ppu"] = {k.lower(): v["ppu"] for k,v in actors.items()}
            if metadata.get("default_position"):
                rules.setdefault("default_position", metadata["default_position"])
        _NANI_ACTOR_RULES = rules
        return _NANI_ACTOR_RULES

    _NANI_BASES = set(_nani_load_actor_rules().get("base_bg_targets", ["MainBackground"]))
    _NANI_OVERLAY_ACTORS = set(_nani_load_actor_rules().get("overlay_actors") or [])
    NANI_BG_MAP = dict(_nani_load_actor_rules().get("bg_map") or {"black": "bg black", "white": "bg white"})
    NANI_ACTOR_DEFAULT = dict(_nani_load_actor_rules().get("actor_default") or {})
    _NANI_CG_APPEARANCE_BG = dict(_nani_load_actor_rules().get("cg_appearance_bg") or {})
    NANI_QUALIFIED_BG_MAP = {}
    for _qk, _qv in (_nani_load_actor_rules().get("qualified_bg_map") or {}).items():
        if "|" in str(_qk):
            _qa, _qb = str(_qk).split("|", 1)
            NANI_QUALIFIED_BG_MAP[(_qa, _qb)] = _qv

    def _nani_extract_id_app(params):
        actor_id = params.get("Id")
        appearance = params.get("Appearance")
        id_app = params.get("IdAndAppearance")
        if isinstance(id_app, _PY_DICT):
            if not actor_id:
                actor_id = id_app.get("name")
            if not appearance:
                appearance = id_app.get("value")
        return (str(actor_id or "").strip(), str(appearance or "").strip())

    def _nani_extract_bg_name(params):
        at = params.get("AppearanceAndTransition")
        if isinstance(at, _PY_DICT) and at.get("name"):
            return str(at.get("name")).strip()
        _, appearance = _nani_extract_id_app(params)
        return appearance

    def _nani_resolve_bg(name, actor_id="MainBackground"):
        if actor_id and actor_id != "MainBackground":
            q = NANI_QUALIFIED_BG_MAP.get((actor_id, name))
            if q and renpy.has_image(q):
                return q
        if name:
            user_map = getattr(store, "nani_bg_map", None) or {}
            if name in user_map and renpy.has_image(user_map[name]):
                return user_map[name]
            mapped = NANI_BG_MAP.get(name)
            if mapped and renpy.has_image(mapped):
                return mapped
            for cand in ("bg " + name, name):
                if renpy.has_image(cand):
                    return cand
        if actor_id and actor_id != "MainBackground":
            if actor_id in NANI_BG_MAP and renpy.has_image(NANI_BG_MAP[actor_id]):
                return NANI_BG_MAP[actor_id]
        return None

    _NANI_SPRITE_MAP = None
    _NANI_SPRITE_CACHE = {}
    _NANI_LAYER_RIGS = {}

    def _nani_load_layer_rig(actor_id):
        key = (actor_id or "").strip().lower()
        if not key:
            return None
        if key in _NANI_LAYER_RIGS:
            return _NANI_LAYER_RIGS[key]
        rel = "data/layers/{}.json".format(key)
        try:
            with renpy.open_file(rel, encoding="utf-8") as f:
                rig = json.load(f)
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_actor._nani_load_layer_rig: {!r}".format(_nani_error))
            rig = None
        _NANI_LAYER_RIGS[key] = rig
        return rig

    # Exact leaf layer paths that are permanently visible on a rig unless explicitly removed.
    _NANI_ALWAYS_ON_LAYERS = tuple(_nani_load_actor_rules().get("always_on_layers") or ())

    def _nani_select_layered_displayable(actor_id, appearance, prev_sel=None):
        """Build a native Ren'Py `Composite` from exported LayeredActor AVIFs.

        Matches original Naninovel `LayeredCharacter` semantics:
          - Default-OFF whitelist: only exact `_NANI_ALWAYS_ON_LAYERS` start enabled.
          - Incremental composition: applies expression tokens onto `prev_sel`
            so partial updates (e.g. `Face/eyes>2` or `Body>Pose_2`) preserve
            unmentioned layers.
        Returns `(displayable, unit_to_px, active_layers_tuple)`.
        """
        rig = _nani_load_layer_rig(actor_id)
        if not rig:
            return None, 1.0, None
        layers = rig.get("layers") or {}
        comp_map = rig.get("comp_map") or {}
        canvas = rig.get("canvas") or [2048, 2048]
        cw, ch = int(canvas[0]), int(canvas[1])

        if prev_sel is not None:
            sel = {p for p in prev_sel if p in layers}
        else:
            sel = {p for p in layers if p in _NANI_ALWAYS_ON_LAYERS}

        def remove_under(prefix):
            pre = prefix + "/"
            for p in list(sel):
                if p == prefix or p.startswith(pre):
                    sel.discard(p)

        def add_under(prefix):
            pre = prefix + "/"
            for p in layers:
                if p == prefix or p.startswith(pre):
                    sel.add(p)

        def apply_tok(tok, depth=0):
            tok = tok.strip()
            if not tok:
                return
            if depth == 0 and tok in comp_map:
                for sub in comp_map[tok].split(","):
                    if sub.strip():
                        apply_tok(sub.strip(), 1)
                return
            if tok.endswith("-"):
                remove_under(tok[:-1])
                return
            if tok.endswith("+"):
                g = tok[:-1]
                remove_under(g)
                add_under(g)
                return
            if ">" in tok:
                left, right = tok.split(">", 1)
                remove_under(left)
                add_under(left + "/" + right)
                return
            if "+" in tok:
                left, right = tok.split("+", 1)
                add_under(left + "/" + right)
                return
            if "-" in tok:
                left, right = tok.split("-", 1)
                remove_under(left + "/" + right)
                return
            # Bare layer path or preset fallback
            if tok in layers:
                sel.add(tok)

        for raw in (appearance or "").split(","):
            if raw.strip():
                apply_tok(raw.strip(), 0)

        if not sel:
            return None, 1.0, ()

        def _layer_tie_rank(path):
            order = _nani_load_actor_rules().get("layer_tie_order") or ()
            if not order:
                return 0
            low = path.lower()
            for rank, token in enumerate(order):
                if str(token).lower() in low:
                    return rank
            return len(order)

        ordered = sorted(
            sel,
            key=lambda p: (
                -float(layers[p].get("z", 0.0)),
                int(layers[p].get("order", 0)),
                _layer_tie_rank(p),
                p,
            ),
        )
        args = []
        for p in ordered:
            info = layers[p]
            pos = info.get("pos") or [0, 0]
            args.append((int(pos[0]), int(pos[1])))
            args.append(info["file"])
        world_units = float(rig.get("world_units", 70.0) or 70.0)
        return Composite((cw, ch), *args), (world_units * 100.0 / float(max(1, cw))), tuple(sorted(sel))

    def _nani_load_sprite_map():
        global _NANI_SPRITE_MAP
        if _NANI_SPRITE_MAP is not None:
            return _NANI_SPRITE_MAP
        try:
            with renpy.open_file("data/sprite_map.json", encoding="utf-8") as f:
                _NANI_SPRITE_MAP = json.load(f)
        except Exception as exc:
            renpy.log("[nani_actor] failed to load sprite_map.json: {!r}".format(exc))
            _NANI_SPRITE_MAP = {"exact": {}, "by_actor": {}}
        return _NANI_SPRITE_MAP

    def _nani_parse_expr_tokens(app):
        """Extract comparable expression/outfit tokens from a LayeredActor string."""
        tokens = {}
        outfit = ""
        for raw in (app or "").split(","):
            t = raw.strip()
            if not t:
                continue
            if ">" in t:
                k, v = t.split(">", 1)
                tokens[k.strip()] = v.strip()
            elif "+" in t:
                k, v = t.split("+", 1)
                tokens[k.strip() + "+" + v.strip()] = "1"
            elif t.endswith("-"):
                tokens[t[:-1].strip()] = "-"
            elif not outfit:
                outfit = t
        return outfit, tokens

    def _nani_resolve_actor_img(actor_id, appearance, tint="#FFFFFF"):
        user_map = getattr(store, "nani_actor_map", None) or {}
        if actor_id in user_map and renpy.has_image(user_map[actor_id]):
            return user_map[actor_id]

        app = (appearance or "").strip()
        tint_u = (str(tint or "#FFFFFF")).strip().upper()
        if app:
            cache_key = (actor_id, app, tint_u)
            if cache_key in _NANI_SPRITE_CACHE:
                return _NANI_SPRITE_CACHE[cache_key]

            smap = _nani_load_sprite_map()
            exact = smap.get("exact") or {}
            app_nc = app.rstrip(",")
            for k in (
                "{}|{}|{}".format(actor_id, app, tint_u),
                "{}|{}|{}".format(actor_id, app_nc, tint_u),
                "{}|{}|#FFFFFF".format(actor_id, app),
                "{}|{}|#FFFFFF".format(actor_id, app_nc),
            ):
                cand = exact.get(k) or exact.get(k.lower())
                if cand and (renpy.has_image(cand) or renpy.loadable(cand)):
                    _NANI_SPRITE_CACHE[cache_key] = cand
                    return cand

            # Fuzzy facial-expression match against composited sprites of this actor.
            # Hard-filter by outfit first so e.g. `formal` never flips to `causal`.
            entries = (smap.get("by_actor") or {}).get(actor_id) or []
            if entries:
                req_outfit, req_tok = _nani_parse_expr_tokens(app_nc)
                same_outfit = []
                if req_outfit:
                    for e_app, e_img in entries:
                        if not renpy.has_image(e_img):
                            continue
                        e_outfit, e_tok = _nani_parse_expr_tokens(e_app)
                        if e_outfit == req_outfit:
                            same_outfit.append((e_app, e_img, e_outfit, e_tok))
                pool = same_outfit if same_outfit else [
                    (e_app, e_img) + _nani_parse_expr_tokens(e_app)
                    for e_app, e_img in entries if renpy.has_image(e_img)
                ]
                best_score = -1
                best_img = None
                raw_weights = _nani_load_actor_rules().get("fuzzy_layer_weights")
                weights = raw_weights if isinstance(raw_weights, _PY_DICT) and raw_weights else None
                min_score = 4 if weights else 2
                for e_app, e_img, e_outfit, e_tok in pool:
                    score = 0
                    if req_outfit and e_outfit == req_outfit:
                        score += 10
                    elif req_outfit and (req_outfit in e_outfit or e_outfit in req_outfit):
                        score += 2
                    if weights:
                        for k, w in weights.items():
                            rv = req_tok.get(k)
                            ev = e_tok.get(k)
                            if rv is not None and rv == ev:
                                score += w
                    else:
                        for k, rv in req_tok.items():
                            if rv is not None and e_tok.get(k) == rv:
                                score += 2
                    if score > best_score:
                        best_score = score
                        best_img = e_img
                if best_img and best_score >= min_score:
                    _NANI_SPRITE_CACHE[cache_key] = best_img
                    return best_img

            # Direct image-name fallback.
            for cand in (actor_id.lower() + "_" + app, app):
                if renpy.has_image(cand):
                    _NANI_SPRITE_CACHE[cache_key] = cand
                    return cand

        default_img = NANI_ACTOR_DEFAULT.get(actor_id)
        if default_img and renpy.has_image(default_img):
            return default_img
        return None

    # Optional (actor_id, appearance) -> asset override map loaded from `data/actor_rules.json`.
    NANI_PROP_MAP = {}
    for _pk, _pv in (_nani_load_actor_rules().get("char_overlay_map") or {}).items():
        if "|" in str(_pk):
            _pa, _pb = str(_pk).split("|", 1)
            NANI_PROP_MAP[(_pa, _pb)] = _pv

    class _NaniOverlayTweenFunc(object):
        """Top-level picklable pos/scale/rotate interpolator for bg_overlay layers."""
        sx = (config.screen_width * 0.5)
        sy = (config.screen_height * 0.5)
        ss = 1.0
        srot = 0.0
        ex = (config.screen_width * 0.5)
        ey = (config.screen_height * 0.5)
        es = 1.0
        erot = 0.0
        dur = 1.0
        x_anc = 0.5
        y_anc = 0.5
        mc = None
        blend = "normal"
        alpha = 1.0
        shader_mode = 0.0
        shader_strength = 1.0

        def __init__(self, sx, sy, ss, srot, ex, ey, es, erot, dur, x_anc=0.5, y_anc=0.5, mc=None, blend="normal", alpha=1.0, shader_mode=0.0, shader_strength=1.0):
            self.sx, self.sy, self.ss, self.srot = float(sx), float(sy), float(ss), float(srot)
            self.ex, self.ey, self.es, self.erot = float(ex), float(ey), float(es), float(erot)
            self.dur = max(0.05, float(dur))
            self.x_anc, self.y_anc = float(x_anc), float(y_anc)
            self.mc = mc
            self.blend = str(blend or "normal")
            self.alpha = float(alpha)
            self.shader_mode = float(shader_mode or 0.0)
            self.shader_strength = float(shader_strength or 1.0)

        def __call__(self, trans, st, at):
            u = min(1.0, max(0.0, st / self.dur))
            sc = self.ss + (self.es - self.ss) * u
            rot = self.srot + (self.erot - self.srot) * u
            trans.xpos = int(self.sx + (self.ex - self.sx) * u)
            trans.ypos = int(self.sy + (self.ey - self.sy) * u)
            trans.xanchor = self.x_anc
            trans.yanchor = self.y_anc
            trans.zoom = 1.0
            trans.xzoom = sc
            trans.yzoom = sc
            trans.rotate = (rot if abs(rot) > 0.01 else None)
            trans.blend = self.blend
            trans.alpha = self.alpha
            if self.mc is not None:
                trans.matrixcolor = self.mc
            if self.shader_mode in (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 9.0):
                trans.shader = "nani.fx_warp"
                trans.u_nani_progress = u
                trans.u_nani_mode = self.shader_mode
                trans.u_nani_strength = (0.0 if u >= 1.0 else self.shader_strength)
                trans.u_nani_alpha = self.alpha
            return 0.016 if st < self.dur else None

    class _NaniCharMoveFunc(object):
        """Top-level picklable smooth character pan/zoom interpolator."""
        sx = (config.screen_width * 0.5)
        sy = float(config.screen_height)
        sz = 1.0
        ex = (config.screen_width * 0.5)
        ey = float(config.screen_height)
        ez = 1.0
        dur = 1.0
        mc = None
        flip_x = False
        x_anc = 0.5
        y_anc = 1.0

        def __init__(self, sx, sy, sz, ex, ey, ez, dur, mc=None, flip_x=False, x_anc=0.5, y_anc=1.0):
            self.sx, self.sy, self.sz = float(sx), float(sy), float(sz)
            self.ex, self.ey, self.ez = float(ex), float(ey), float(ez)
            self.dur = max(0.05, float(dur))
            self.mc = mc
            self.flip_x = bool(flip_x)
            self.x_anc = float(x_anc)
            self.y_anc = float(y_anc)

        def __call__(self, trans, st, at):
            u = min(1.0, max(0.0, st / self.dur))
            u = u * u * (3.0 - 2.0 * u)
            z = self.sz + (self.ez - self.sz) * u
            trans.xpos = int(self.sx + (self.ex - self.sx) * u)
            trans.ypos = int(self.sy + (self.ey - self.sy) * u)
            trans.xanchor = self.x_anc
            trans.yanchor = self.y_anc
            # In Ren'Py, zoom multiplies xzoom/yzoom; explicitly reset zoom=1.0 so sticky_positions never double-scales.
            trans.zoom = 1.0
            trans.xzoom = -z if self.flip_x else z
            trans.yzoom = z
            if self.mc is not None:
                trans.matrixcolor = self.mc
            return 0.0 if st < self.dur else None

    class _NaniAnimFunc(object):
        """Top-level picklable AnimateActor callback (float / jitter / dream pulse)."""
        y_amp = 0.0
        x_amp = 0.0
        period = 4.0
        loop = True
        pulse_sat = False
        invert = False

        y_track = None
        y_lerp = None
        s_lerp = None

        def __init__(self, y_amp=0.0, x_amp=0.0, period=4.0, loop=True, pulse_sat=False, invert=False, y_track=None, y_lerp=None, s_lerp=None):
            self.y_track = y_track
            self.y_lerp = y_lerp
            self.s_lerp = s_lerp
            self.y_amp = float(y_amp)
            self.x_amp = float(x_amp)
            self.period = max(0.2, float(period))
            self.loop = bool(loop)
            self.pulse_sat = bool(pulse_sat)
            self.invert = bool(invert)

        def __call__(self, trans, st, at):
            t = st if self.loop else min(st, self.period)
            u_lin = min(1.0, max(0.0, t / self.period))
            u_ease = u_lin * u_lin * (3.0 - 2.0 * u_lin)
            phase = u_lin * math.pi * 2.0
            if self.y_lerp is not None and not self.loop:
                a, b = self.y_lerp
                trans.yoffset = a + (b - a) * u_ease
            elif self.y_track:
                a, b, da, db = self.y_track
                u = t % (da + db)
                start = 0.0 if t < da + db else b
                if u < da:
                    trans.yoffset = start + (a - start) * u / da
                else:
                    trans.yoffset = a + (b - a) * (u - da) / db
            elif self.y_amp:
                trans.yoffset = math.sin(phase) * self.y_amp
            if self.s_lerp is not None and not self.loop:
                sa, sb = self.s_lerp
                s_val = sa + (sb - sa) * u_ease
                trans.zoom = 1.0
                trans.xzoom = s_val
                trans.yzoom = s_val
            if self.x_amp:
                trans.xoffset = math.sin(phase * 3.0) * self.x_amp
            if self.pulse_sat:
                s = 1.0 + 0.25 * math.sin(phase)
                mc = SaturationMatrix(s)
                if self.invert:
                    mc = InvertMatrix(1.0) * mc
                trans.matrixcolor = mc
            elif self.invert:
                trans.matrixcolor = InvertMatrix(1.0)
            if not self.loop and st >= self.period:
                return None
            return 0.03

    _NANI_MANIFEST = None
    _NANI_UNITY_BGS = None
    _NANI_UNITY_PROPS = None

    def _nani_load_manifest():
        global _NANI_MANIFEST
        if _NANI_MANIFEST is not None:
            return _NANI_MANIFEST
        try:
            with renpy.open_file("data/asset_manifest.json", encoding="utf-8") as f:
                _NANI_MANIFEST = json.load(f)
        except Exception as exc:
            renpy.log("[nani_actor] failed to load asset_manifest.json: {!r}".format(exc))
            _NANI_MANIFEST = {"bg": {}, "props": {}, "bgm": {}}
        return _NANI_MANIFEST

    def _nani_load_unity_bgs():
        global _NANI_UNITY_BGS
        if _NANI_UNITY_BGS is not None:
            return _NANI_UNITY_BGS
        try:
            with renpy.open_file("data/unity_bgs_index.json", encoding="utf-8") as f:
                _NANI_UNITY_BGS = json.load(f)
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_actor._nani_load_unity_bgs: {!r}".format(_nani_error))
            _NANI_UNITY_BGS = {}
        return _NANI_UNITY_BGS

    def _nani_load_unity_props():
        global _NANI_UNITY_PROPS
        if _NANI_UNITY_PROPS is not None:
            return _NANI_UNITY_PROPS
        try:
            with renpy.open_file("data/unity_props_index.json", encoding="utf-8") as f:
                _NANI_UNITY_PROPS = json.load(f)
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_actor._nani_load_unity_props: {!r}".format(_nani_error))
            _NANI_UNITY_PROPS = {}
        return _NANI_UNITY_PROPS

    def _nani_extract_tint_matrix(tint_val, invert=False):
        """Return a Ren'Py Matrix combining TintColor and InvertMatrix, never None."""
        tint = str(tint_val or "").strip()
        mc = None
        if tint and tint.upper() not in ("#FFFFFF", "#FFFFFFFF", "WHITE"):
            try:
                mc = TintMatrix(tint)
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_actor._nani_extract_tint_matrix: {!r}".format(_nani_error))
                mc = None
        if invert:
            inv = InvertMatrix(1.0)
            return (inv * mc) if mc is not None else inv
        return mc if mc is not None else IdentityMatrix()

    def _nani_extract_rot_z(params):
        """Convert Unity Z-axis Rotation (CCW degrees) to Ren'Py `rotate` (CW degrees)."""
        rot = params.get("Rotation")
        if isinstance(rot, _PY_LIST) and len(rot) >= 3 and rot[2] is not None:
            try:
                return -float(rot[2])
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_actor._nani_extract_rot_z: {!r}".format(_nani_error))
                return 0.0
        return 0.0

    def _nani_extract_euler_2d(params):
        """Project Unity 3D Euler Rotation [rx, ry, rz] onto 2D orthographic transform.

        Returns `(sx_mul, sy_mul, rot_z, edge_on)`:
          - Pure 2D Z rotation [0, 0, rz] yields `(1.0, 1.0, -rz, False)`.
          - X/Y rotation by ~90 deg (e.g. [-180, -90, 90]) turns the sprite edge-on -> alpha = 0.0.
            the sprite plane edge-on to the orthographic camera so it vanishes (`edge_on=True`).
        """
        rot = params.get("Rotation")
        if not (isinstance(rot, _PY_LIST) and len(rot) >= 3):
            return 1.0, 1.0, 0.0, False
        try:
            rx = float(rot[0] or 0.0)
            ry = float(rot[1] or 0.0)
            rz = float(rot[2] or 0.0)
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_actor._nani_extract_euler_2d: {!r}".format(_nani_error))
            return 1.0, 1.0, 0.0, False
        sy_mul = math.cos(math.radians(rx))
        sx_mul = math.cos(math.radians(ry))
        edge_on = (abs(sx_mul) < 0.01 or abs(sy_mul) < 0.01)
        return sx_mul, sy_mul, -rz, edge_on

    def _nani_extract_trans_name(params):
        t = params.get("Transition")
        if t and isinstance(t, str) and t.strip():
            return t.strip().split("|")[0].strip()
        aat = params.get("AppearanceAndTransition")
        if isinstance(aat, _PY_DICT) and aat.get("value"):
            return str(aat["value"]).strip()
        return ""

    def _nani_bg_cover_zoom(bg_meta):
        """Compute MatchMode=Crop scale for a background/CG so 16:9 high-res CGs (e.g. 2500x1408,
        2560x1440, 3136x1764) and undersized BGs (e.g. 1620x1080) fit 1920x1080 cleanly while
        keeping wider panoramic backgrounds at 1.0 for panning."""
        sz = (bg_meta or {}).get("size")
        if not (isinstance(sz, _PY_LIST) and len(sz) >= 2):
            return 1.0
        try:
            bw, bh = float(sz[0]), float(sz[1])
            if bw <= 0 or bh <= 0:
                return 1.0
            if bw < float(config.screen_width) or bh < float(config.screen_height):
                return max(float(config.screen_width) / bw, float(config.screen_height) / bh)
            if bw > float(config.screen_width) and bh > float(config.screen_height) and abs((bw / bh) - (config.screen_width / float(config.screen_height))) < 0.08:
                return max(float(config.screen_width) / bw, float(config.screen_height) / bh)
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_actor._nani_bg_cover_zoom: {!r}".format(_nani_error))
        return 1.0

    def _nani_calc_zorder(pos, default=10, offset=0, min_z=None):
        """Convert Naninovel ScenePosition[2] depth (-Z = closer) to Ren'Py zorder."""
        z = default
        if isinstance(pos, _PY_LIST) and len(pos) >= 3 and pos[2] is not None:
            try:
                z = int(round(-float(pos[2]) * 10.0)) + offset
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_actor._nani_calc_zorder: {!r}".format(_nani_error))
                z = default
        if min_z is not None:
            z = max(min_z, z)
        return z

    def _nani_resolve_bg_file(name, actor_id="MainBackground"):
        man = _nani_load_manifest()
        m = man.get("bg") or {}
        meta_map = man.get("bg_meta") or {}
        ub = _nani_load_unity_bgs()
        al, nl = (actor_id or "mainbackground").lower(), (name or "").lower()
        # Qualified appearances can repeat the actor directory (Actor/Name).
        if nl.startswith(al + "/") and (al + "|" + nl) not in ub:
            nl = nl[len(al)+1:]
        u_info = ub.get("{}|{}".format(al, nl)) or ub.get("mainbackground|{}".format(nl)) or {}
        for k in ("{}|{}".format(actor_id, name), "MainBackground|{}".format(name), "{}|".format(actor_id)):
            rel = m.get(k)
            if rel and renpy.loadable(rel):
                out_meta = dict(meta_map.get(k) or {})
                if "size" not in out_meta and u_info.get("size"):
                    out_meta["size"] = list(u_info["size"])
                return rel, out_meta
        for uk in ("{}|{}".format(al, nl), "mainbackground|{}".format(nl)):
            info = ub.get(uk)
            if info and info.get("file") and renpy.loadable(info["file"]):
                umeta = {}
                if info.get("wide"):
                    umeta["wide"] = True
                if info.get("size"):
                    umeta["size"] = list(info["size"])
                return info["file"], umeta
        if nl and not al == "mainbackground":
            for uk, info in ub.items():
                if uk.startswith(al + "|") and info and info.get("file") and renpy.loadable(info["file"]):
                    umeta = {}
                    if info.get("wide"):
                        umeta["wide"] = True
                    if info.get("size"):
                        umeta["size"] = list(info["size"])
                    return info["file"], umeta
        return None, {}

    def _nani_resolve_prop_file(actor_id, appearance):
        man = _nani_load_manifest()
        m = man.get("props") or {}
        meta_map = man.get("prop_meta") or {}
        for k in ("{}|{}".format(actor_id, appearance), "{}|".format(actor_id)):
            rel = m.get(k)
            if rel and renpy.loadable(rel):
                return rel, (meta_map.get(k) or {})
        up = _nani_load_unity_props()
        al, app_l = (actor_id or "").lower(), (appearance or "").lower()
        info = up.get("{}|{}".format(al, app_l))
        if not info:
            # Fallback to common default appearances when omitted or unbundled.
            for fb in ("1", "normal", "default"):
                info = up.get("{}|{}".format(al, fb))
                if info:
                    break
        if not info and al:
            prefix = al + "|"
            for uk in sorted(up.keys()):
                if uk.startswith(prefix) and not uk.endswith("|null"):
                    info = up[uk]
                    break
        if info and info.get("file") and renpy.loadable(info["file"]):
            # Naninovel CharacterActor anchors at bottom-center [0.5, 0.0] (yanchor=1.0),
            # regardless of the inner Unity Sprite's [0.5, 0.5] pivot.
            pmeta = {"pivot": [0.5, 0.0]}
            if info.get("size"):
                pmeta["size"] = list(info["size"])
            return info["file"], pmeta
        return None, {}

    def _nani_meta_transforms(meta):
        """Convert asset_manifest render attributes (wide/invert/blend/alpha) to runtime Transforms."""
        out = []
        if not meta:
            return out
        if meta.get("wide") and hasattr(store, "bg_wide"):
            out.append(store.bg_wide)
        kw = {}
        if meta.get("invert"):
            kw["matrixcolor"] = InvertMatrix(1.0)
        if meta.get("blend"):
            kw["blend"] = str(meta["blend"])
        if meta.get("alpha") is not None:
            kw["alpha"] = float(meta["alpha"])
        if kw:
            out.append(Transform(**kw))
        return out

    def _nani_prop_geometry(params, meta=None):
        pos = params.get("ScenePosition")
        meta = meta or {}
        piv = meta.get("pivot")
        if isinstance(piv, _PY_LIST) and len(piv) >= 2:
            x_anc = float(piv[0])
            y_anc = 1.0 - float(piv[1])
        else:
            x_anc = 0.5
            y_anc = 0.5
        # Bottom-anchored CharacterActors default to screen bottom (yp=0.0 -> y=1080);
        # centered props/overlays default to screen center (yp=50.0).
        xp, yp = 50.0, (0.0 if y_anc >= 0.99 else 50.0)
        if isinstance(pos, _PY_LIST):
            if len(pos) >= 1 and pos[0] is not None:
                try:
                    xp = float(pos[0])
                except Exception as _nani_error:
                    renpy.log("[NANI_WARN] nani_actor._nani_prop_geometry: {!r}".format(_nani_error))
            if len(pos) >= 2 and pos[1] is not None:
                try:
                    yp = float(pos[1])
                except Exception as _nani_error:
                    renpy.log("[NANI_WARN] nani_actor._nani_prop_geometry: {!r}".format(_nani_error))
        if not (isinstance(piv, _PY_LIST) and len(piv) >= 2):
            y_anc = 1.0 if yp <= 25.0 else 0.5
        sc = 1.0
        has_explicit_scale = False
        scale = params.get("Scale")
        if isinstance(scale, _PY_LIST) and len(scale) >= 1 and scale[0] is not None:
            try:
                v = float(scale[0])
                if v > 0.0:
                    sc = v
                    has_explicit_scale = True
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_actor._nani_prop_geometry: {!r}".format(_nani_error))
        if not has_explicit_scale and y_anc >= 0.99:
            sz = meta.get("size")
            if isinstance(sz, _PY_LIST) and len(sz) >= 2:
                try:
                    sh = float(sz[1])
                    if sh > float(config.screen_height):
                        sc = min(1.0, (float(config.screen_height) * 0.92) / sh)
                except Exception as _nani_error:
                    renpy.log("[NANI_WARN] nani_actor._nani_prop_geometry: {!r}".format(_nani_error))
        return (
            int(xp / 100.0 * float(config.screen_width)),
            int((1.0 - yp / 100.0) * float(config.screen_height)),
            x_anc,
            y_anc,
            sc,
        )

    def _nani_prop_transform(params, meta=None, function=None):
        px, py, x_anc, y_anc, sc = _nani_prop_geometry(params, meta)
        return Transform(xpos=px, ypos=py, xanchor=x_anc, yanchor=y_anc, zoom=1.0, xzoom=sc, yzoom=sc,
                         xoffset=0, yoffset=0, function=function)

    def _nani_char_coords_and_scale(actor_id, pos, scale):
        rules = _nani_load_actor_rules()
        default_x_map = rules.get("default_actor_x") or {}
        default_pos = rules.get("default_position")
        cx = int(default_x_map.get(actor_id, round(default_pos[0]*config.screen_width) if default_pos else config.screen_width // 2))
        cy = int(round((1-default_pos[1])*config.screen_height)) if default_pos else int(rules.get("default_char_y", config.screen_height))
        raw_scale = float(rules.get("default_char_scale", 1.0))
        if isinstance(scale, _PY_LIST) and len(scale) >= 1 and scale[0] is not None:
            try:
                s = float(scale[0])
                if s > 0.01:
                    raw_scale = max(0.05, min(2.0, s))
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_actor._nani_char_coords_and_scale: {!r}".format(_nani_error))
        if isinstance(pos, _PY_LIST):
            if len(pos) >= 1 and pos[0] is not None:
                try:
                    cx = int(float(pos[0]) / 100.0 * float(config.screen_width))
                except Exception as _nani_error:
                    renpy.log("[NANI_WARN] nani_actor._nani_char_coords_and_scale: {!r}".format(_nani_error))
            if len(pos) >= 2 and pos[1] is not None:
                try:
                    yp = float(pos[1])
                    # Exact Unity Naninovel DefaultPivot = (0.5, 0.0), PixelsPerUnit = 100.0.
                    cy = round((1.0 - yp / 100.0) * float(config.screen_height))
                except Exception as _nani_error:
                    renpy.log("[NANI_WARN] nani_actor._nani_char_coords_and_scale: {!r}".format(_nani_error))
        return cx, cy, raw_scale

    # VideoClip background overlays (auto-loaded from data/unity_videos_index.json).
    _NANI_UNITY_VIDEOS = None
    NANI_VIDEO_BG_MAP = dict(_nani_load_actor_rules().get("video_bg_map") or {})

    def _nani_load_unity_videos():
        global _NANI_UNITY_VIDEOS
        if _NANI_UNITY_VIDEOS is not None:
            return _NANI_UNITY_VIDEOS
        try:
            with renpy.open_file("data/unity_videos_index.json", encoding="utf-8") as f:
                raw = json.load(f)
            _NANI_UNITY_VIDEOS = raw.get("videos") or {}
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_actor._nani_load_unity_videos: {!r}".format(_nani_error))
            _NANI_UNITY_VIDEOS = {}
        return _NANI_UNITY_VIDEOS

    _NANI_MOVIE_CHANNELS = tuple("nani_mov_{}".format(i) for i in range(8))
    for _mch in _NANI_MOVIE_CHANNELS:
        renpy.music.register_channel(_mch, mixer="sfx", loop=True, movie=True)

    def _nani_movie_channel(tag):
        """Return a dedicated Ren'Py movie channel for `tag` so simultaneous/sequential videos never cross-talk."""
        t = str(tag or "bg").strip().lower()
        # Stable hash into dedicated movie channel pool
        h = 0
        for ch in t:
            h = (h * 31 + ord(ch)) & 0xFFFF
        return _NANI_MOVIE_CHANNELS[h % len(_NANI_MOVIE_CHANNELS)]

    def _nani_stop_video_channel(tag):
        try:
            renpy.music.stop(channel=_nani_movie_channel(tag), fadeout=0.0)
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_actor._nani_stop_video_channel: {!r}".format(_nani_error))

    def _nani_resolve_video_bg(target, bg_name):
        vidx = _nani_load_unity_videos()
        al, nl = (target or "mainbackground").lower(), (bg_name or "").lower()
        info = vidx.get("{}|{}".format(al, nl))
        if info and info.get("file") and renpy.loadable(info["file"]):
            sz = info.get("size") or [1920, 1080]
            return (
                info["file"],
                bool(info.get("side_mask", False)),
                bool(info.get("loop", False)),
                (int(sz[0]), int(sz[1])),
            )
        fallback = NANI_VIDEO_BG_MAP.get(bg_name)
        if fallback and renpy.loadable(fallback[0]):
            return fallback
        return None

    def _nani_handle_bg(params, ev_id, line):
        actor_id, _ = _nani_extract_id_app(params)
        target = actor_id or "MainBackground"
        if target in _NANI_OVERLAY_ACTORS:
            # Overlay layer — never replace the base background!
            cur = dict(store.nani_actors or {})
            cur[target] = {"kind": "overlay", "visible": True}
            store.nani_actors = cur
            return True

        bg_name = _nani_extract_bg_name(params) or target
        is_base_bg = target in _nani_load_actor_rules().get("base_bg_targets", ["MainBackground"])
        vid_info = _nani_resolve_video_bg(target, bg_name)
        if vid_info:
            vfile, side_mask, vloop, vsize = vid_info
            vtag = "bg" if is_base_bg else target.lower()
            vch = _nani_movie_channel(vtag)
            disp = Movie(play=vfile, channel=vch, side_mask=side_mask, loop=vloop, size=vsize)
            if is_base_bg:
                bg_zord = _nani_calc_zorder(params.get("ScenePosition"), default=-1)
                renpy.show("bg", what=disp, zorder=bg_zord, at_list=[Transform(xalign=0.5, yalign=0.5, matrixcolor=IdentityMatrix(), blend="normal", alpha=1.0)])
            else:
                tag = target.lower()
                cur = dict(store.nani_actors or {})
                old_ent = cur.get(target) or {}
                pos_z = params.get("ScenePosition")
                zord = _nani_calc_zorder(pos_z, default=int(old_ent.get("zorder", 12)), offset=0, min_z=0)
                cur[target] = {"kind": "bg_overlay", "visible": True, "video": vfile, "video_channel": vch, "zorder": zord, "params": dict(params)}
                store.nani_actors = cur
                tr = _nani_prop_transform(params, {"pivot": [0.5, 0.5]}) if isinstance(pos_z, _PY_LIST) and len(pos_z) >= 2 else Transform(xalign=0.5, yalign=0.5)
                renpy.show(tag, what=disp, zorder=zord, at_list=[tr])
            return True
        bg_file, bg_meta = _nani_resolve_bg_file(bg_name, target)
        img_name = None if bg_file else _nani_resolve_bg(bg_name, target)
        dur = 0.0
        try:
            dur = float(params.get("Duration") or 0.0)
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_actor._nani_handle_bg: {!r}".format(_nani_error))
            dur = 0.0

        store.nani_active_bg = bg_name
        # Full-screen opaque backgrounds / CGs use tag "bg"; secondary VFX/overlay background actors
        # render on their own tag so they never wipe out MainBackground. CG layers with explicit
        # foreground depth (e.g. z < -0.5) also render on their own tag with that depth.
        pos_z_check = params.get("ScenePosition")
        cg_has_depth = (
            target in _NANI_BASES and target != "MainBackground"
            and isinstance(pos_z_check, _PY_LIST)
            and len(pos_z_check) >= 3
            and pos_z_check[2] is not None
            and float(pos_z_check[2]) < -0.5
        )
        is_base_bg = target in _nani_load_actor_rules().get("base_bg_targets", ["MainBackground"]) and not cg_has_depth
        if bg_file:
            if is_base_bg:
                bg_ox = 0
                bg_oy = 0
                pos_xy = params.get("ScenePosition")
                if isinstance(pos_xy, _PY_LIST):
                    if len(pos_xy) >= 1 and pos_xy[0] is not None:
                        try:
                            bg_ox = int(round((float(pos_xy[0]) - 50.0) / 100.0 * float(config.screen_width)))
                        except Exception as _nani_error:
                            renpy.log("[NANI_WARN] nani_actor._nani_handle_bg: {!r}".format(_nani_error))
                            bg_ox = 0
                    if len(pos_xy) >= 2 and pos_xy[1] is not None:
                        try:
                            bg_oy = int(round((50.0 - float(pos_xy[1])) / 100.0 * float(config.screen_height)))
                        except Exception as _nani_error:
                            renpy.log("[NANI_WARN] nani_actor._nani_handle_bg: {!r}".format(_nani_error))
                            bg_oy = 0
                stored_meta = dict(bg_meta)
                stored_meta["offset"] = [bg_ox, bg_oy]
                bg_zord = _nani_calc_zorder(pos_xy, default=-1)
                # Optional rule: promote a foreground blackout background above active overlays.
                boost = _nani_load_actor_rules().get("blackout_zorder_boost")
                if isinstance(boost, _PY_DICT):
                    b_target = boost.get("target", "MainBackground")
                    b_name = boost.get("bg_name", "black")
                    b_min = int(boost.get("min_z", 40))
                    b_z = int(boost.get("target_z", 55))
                    if target == b_target and bg_name == b_name and bg_zord >= b_min:
                        bg_zord = max(bg_zord, b_z)
                stored_meta["zorder"] = bg_zord
                cover_zoom = _nani_bg_cover_zoom(bg_meta)
                bg_scale_param = params.get("Scale")
                if isinstance(bg_scale_param, _PY_LIST) and len(bg_scale_param) >= 1 and bg_scale_param[0] is not None:
                    try:
                        bs = float(bg_scale_param[0])
                        if bs > 0.0:
                            cover_zoom = cover_zoom * bs
                    except Exception as _nani_error:
                        renpy.log("[NANI_WARN] nani_actor._nani_handle_bg: {!r}".format(_nani_error))
                stored_meta["scale"] = cover_zoom
                if target == "MainBackground":
                    store.nani_main_bg = (bg_file, stored_meta)
                # Single outermost Transform explicitly sets EVERY sticky property so prior
                # InvertMatrix / TintMatrix / zoom / offset / blend / alpha / rotate can NEVER leak.
                bg_mc = _nani_extract_tint_matrix(params.get("TintColor"), invert=bool(bg_meta.get("invert")))
                bg_rot = _nani_extract_rot_z(params)
                bg_trans_name = _nani_extract_trans_name(params)
                bg_shader_mode = nani_transition_mode(bg_trans_name) if hasattr(store, "nani_transition_mode") else 0.0
                bg_tr_kw = {
                    "xalign": 0.5, "yalign": 0.5,
                    "xoffset": bg_ox, "yoffset": bg_oy,
                    "zoom": cover_zoom, "xzoom": 1.0, "yzoom": 1.0,
                    "rotate": (bg_rot if abs(bg_rot) > 0.01 else None),
                    "matrixcolor": bg_mc,
                    "blend": str(bg_meta["blend"]) if bg_meta.get("blend") else "normal",
                    "alpha": float(bg_meta["alpha"]) if bg_meta.get("alpha") is not None else 1.0,
                }
                if bg_shader_mode in (1.0, 2.0, 3.0, 4.0, 5.0, 9.0) and dur > 0.0 and hasattr(store, "_NaniShaderWarpFunc"):
                    bg_tr_kw["function"] = _NaniShaderWarpFunc(mode=bg_shader_mode, dur=min(dur, 6.0), loop=False, strength=1.0)
                # Sweep any actors previously marked visible=False (e.g. non-blocking HideActors fade-outs)
                # and clear any stale global Blur when switching MainBackground.
                if target == "MainBackground":
                    cur_actors = store.nani_actors or {}
                    for a_key, a_val in list(cur_actors.items()):
                        if isinstance(a_val, _PY_DICT) and not a_val.get("visible", True):
                            a_tag = str(a_key).lower()
                            if renpy.showing(a_tag):
                                renpy.hide(a_tag)
                    if hasattr(store, "nani_clear_blur"):
                        store.nani_clear_blur(None)
                renpy.show("bg", what=Image(bg_file), zorder=bg_zord, at_list=[Transform(**bg_tr_kw)])
                # Re-apply active camera bounds against the new MainBackground so a clamp from
                # a previously offset background (e.g. [62, 50] -> [50, 50]) can NEVER stick on master.
                if target == "MainBackground" and hasattr(store, "nani_cam_move"):
                    cam = getattr(store, "nani_cam", None) or {"x": 0.0, "y": 0.0, "zoom": 0.0, "roll": 0.0}
                    store.nani_cam_move(cam.get("x", 0.0), cam.get("y", 0.0), cam.get("zoom", 0.0), cam.get("roll", 0.0), dur=0.0)
            else:
                tag = target.lower()
                cur = dict(store.nani_actors or {})
                old_ent = cur.get(target) or {}
                was_visible = bool(old_ent.get("visible", False)) and renpy.showing(tag)
                pos_z = params.get("ScenePosition")
                zord = _nani_calc_zorder(pos_z, default=int(old_ent.get("zorder", 12)), offset=0, min_z=0)
                meta_with_piv = dict(bg_meta)
                meta_with_piv.setdefault("pivot", [0.5, 0.5])
                ov_mc = _nani_extract_tint_matrix(params.get("TintColor"), invert=bool(bg_meta.get("invert")))
                ov_rot = _nani_extract_rot_z(params)
                ov_blend = str(bg_meta["blend"]) if bg_meta.get("blend") else "normal"
                ov_alpha = float(bg_meta["alpha"]) if bg_meta.get("alpha") is not None else 1.0
                ov_fn = None
                ov_tweened = False
                bg_trans_name = _nani_extract_trans_name(params)
                ov_mode = nani_transition_mode(bg_trans_name) if hasattr(store, "nani_transition_mode") else 0.0
                if isinstance(pos_z, _PY_LIST) and len(pos_z) >= 2:
                    px, py, x_anc, y_anc, sc = _nani_prop_geometry(params, meta_with_piv)
                    # Apply exact 16:9 cover/fit scale on high-res CG overlays (e.g. >1920x1080).
                    if target in _NANI_BASES and target != "MainBackground":
                        sc = sc * _nani_bg_cover_zoom(bg_meta)
                    prev_x = old_ent.get("screen_x")
                    prev_y = old_ent.get("screen_y")
                    prev_sc = old_ent.get("zoom")
                    prev_rot = old_ent.get("rot", 0.0)
                    changed = (
                        was_visible
                        and prev_x is not None
                        and prev_y is not None
                        and prev_sc is not None
                        and (abs(px - prev_x) > 1 or abs(py - prev_y) > 1 or abs(sc - prev_sc) > 0.01 or abs(ov_rot - prev_rot) > 0.1)
                        and dur > 0.05
                    )
                    if getattr(store, "n2r4a_replaying", False):
                        dur = 0.0
                        changed = False
                    if changed:
                        ov_tweened = True
                        ov_tween_obj = _NaniOverlayTweenFunc(
                            prev_x, prev_y, prev_sc, prev_rot,
                            px, py, sc, ov_rot, dur,
                            x_anc=x_anc, y_anc=y_anc, mc=ov_mc, blend=ov_blend, alpha=ov_alpha,
                            shader_mode=(ov_mode if ov_mode in (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 9.0) else 0.0),
                        )
                        tr = Transform(function=ov_tween_obj)
                    else:
                        ov_tween_obj = None
                        if ov_mode in (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 9.0) and dur > 0.0 and hasattr(store, "_NaniShaderWarpFunc"):
                            ov_fn = _NaniShaderWarpFunc(mode=ov_mode, dur=min(dur, 6.0), loop=False, strength=1.0)
                        tr = Transform(
                            xpos=px, ypos=py, xanchor=x_anc, yanchor=y_anc,
                            zoom=1.0, xzoom=sc, yzoom=sc, xoffset=0, yoffset=0,
                            rotate=(ov_rot if abs(ov_rot) > 0.01 else None), matrixcolor=ov_mc,
                            blend=ov_blend, alpha=ov_alpha, function=ov_fn,
                        )
                    cur[target] = {
                        "kind": "bg_overlay", "visible": True, "file": bg_file, "meta": meta_with_piv,
                        "params": dict(params), "zorder": zord,
                        "screen_x": px, "screen_y": py, "zoom": sc, "rot": ov_rot,
                        "tween_fn": ov_tween_obj,
                    }
                    at_list = [tr]
                else:
                    if ov_mode in (1.0, 2.0, 3.0, 4.0, 5.0, 9.0) and dur > 0.0 and hasattr(store, "_NaniShaderWarpFunc"):
                        ov_fn = _NaniShaderWarpFunc(mode=ov_mode, dur=min(dur, 6.0), loop=False, strength=1.0)
                    cur[target] = {
                        "kind": "bg_overlay", "visible": True, "file": bg_file, "meta": meta_with_piv,
                        "params": dict(params), "zorder": zord, "rot": ov_rot,
                    }
                    at_list = [Transform(
                        xalign=0.5, yalign=0.5, rotate=(ov_rot if abs(ov_rot) > 0.01 else None), matrixcolor=ov_mc,
                        blend=ov_blend, alpha=ov_alpha, function=ov_fn,
                    )]
                store.nani_actors = cur
                renpy.show(tag, what=Image(bg_file), zorder=zord, at_list=at_list)
                if ov_tweened:
                    return True
            if dur > 0.0:
                bg_trans_name = _nani_extract_trans_name(params)
                tr_obj = nani_make_transition(bg_trans_name, min(dur, 1.5)) if hasattr(store, "nani_make_transition") else Dissolve(min(dur, 1.2))
                renpy.with_statement(tr_obj, paired=False)
        elif img_name:
            fb_zord = _nani_calc_zorder(params.get("ScenePosition"), default=(-1 if is_base_bg else 12))
            if is_base_bg:
                renpy.show(img_name, tag="bg", zorder=fb_zord)
            else:
                renpy.show(img_name, tag=target.lower(), zorder=fb_zord)
            if dur > 0.0:
                renpy.with_statement(Dissolve(min(dur, 1.2)), paired=False)
        else:
            nani_warn("UNMAPPED_BG", ev_id, "{}:{}".format(target, bg_name))
        return True

    def _nani_handle_char(params, ev_id, line):
        actor_id, appearance = _nani_extract_id_app(params)
        if not actor_id:
            return False

        # One-shot appearance override hook (consumed copy-on-write for rollback safety).
        # Consume copy-on-write to keep Ren'Py rollback safe.
        ov_map = getattr(store, "nani_char_app_override", None)
        if ov_map and actor_id in ov_map and appearance:
            ov_val = ov_map[actor_id]
            new_ov = dict(ov_map)
            new_ov.pop(actor_id, None)
            store.nani_char_app_override = new_ov
            if isinstance(ov_val, _PY_LIST) and len(ov_val) == 2:
                appearance = appearance.replace(str(ov_val[0]), str(ov_val[1]))
            elif isinstance(ov_val, str):
                appearance = ov_val

        # Handle special CG appearance layers that map directly to full-screen backgrounds.
        if actor_id == _nani_load_actor_rules().get("appearance_bg_actor") and appearance in _NANI_CG_APPEARANCE_BG:
            cg_img = _NANI_CG_APPEARANCE_BG[appearance]
            if renpy.has_image(cg_img):
                cg_zord = _nani_calc_zorder(params.get("ScenePosition"), default=-1)
                renpy.show(cg_img, tag="bg", zorder=cg_zord)
                renpy.with_statement(Dissolve(0.45), paired=False)
                return True
            nani_warn("MISSING_BG", ev_id, "{}:{} -> {}".format(actor_id, appearance, cg_img))
            return False

        if actor_id in _nani_load_actor_rules().get("fullscreen_actors", ()):
            rel, meta = _nani_resolve_prop_file(actor_id, appearance)
            if rel:
                renpy.show(actor_id.lower(), what=Image(rel), zorder=_nani_calc_zorder(params.get("ScenePosition"), default=1),
                           at_list=[Transform(xalign=0.5, yalign=0.5)])
                return True
        if actor_id in _NANI_OVERLAY_ACTORS:
            return True

        # VideoClip character actors (e.g. animated screen/overlay video layers).
        vid_info = _nani_resolve_video_bg(actor_id, appearance)
        if vid_info:
            vfile, side_mask, vloop, vsize = vid_info
            tag = actor_id.lower()
            vch = _nani_movie_channel(tag)
            visible = bool(params["Visible"]) if "Visible" in params else True
            cur = dict(store.nani_actors or {})
            old_ent = cur.get(actor_id) or {}
            pos_z = params.get("ScenePosition")
            zord = _nani_calc_zorder(pos_z, default=int(old_ent.get("zorder", 10)))
            cur[actor_id] = {"kind": "char", "visible": visible, "video": vfile, "video_channel": vch, "zorder": zord, "params": dict(params)}
            store.nani_actors = cur
            if not visible:
                if renpy.showing(tag):
                    renpy.hide(tag)
                _nani_stop_video_channel(tag)
                return True
            tr = _nani_prop_transform(params, {"pivot": [0.5, 0.0]})
            disp = Movie(play=vfile, channel=vch, side_mask=side_mask, loop=vloop, size=vsize)
            renpy.show(tag, what=disp, zorder=zord, at_list=[tr])
            return True

        # Render prop / non-layered actors from asset_manifest.json / unity_props_index.json
        # (never shadow native LayeredActor rigs loaded via data/layers/*.json).
        # If appearance is omitted, inherit previous prop file first.
        _prior_prop = (store.nani_actors or {}).get(actor_id) or {}
        if _nani_load_layer_rig(actor_id):
            prop_file, prop_meta = None, {}
        elif not appearance and _prior_prop.get("file") and renpy.loadable(_prior_prop["file"]):
            prop_file, prop_meta = _prior_prop["file"], dict(_prior_prop.get("meta") or {})
        else:
            prop_file, prop_meta = _nani_resolve_prop_file(actor_id, appearance)
        character_sprite = actor_id.lower() in _nani_load_actor_rules().get("character_pivots", {})
        if prop_file and not character_sprite:
            tag = actor_id.lower()
            visible = bool(params["Visible"]) if "Visible" in params else True
            px, py, x_anc, y_anc, sc = _nani_prop_geometry(params, prop_meta)
            cur = dict(store.nani_actors or {})
            old_entry = cur.get(actor_id) or {}
            was_visible = bool(old_entry.get("visible", False)) and renpy.showing(tag)
            prev_x = old_entry.get("screen_x")
            prev_y = old_entry.get("screen_y")
            prev_z = old_entry.get("zoom")
            pos_z = params.get("ScenePosition")
            zord = _nani_calc_zorder(pos_z, default=int(old_entry.get("zorder", 10)))
            cur[actor_id] = {
                "kind": "char",
                "visible": visible,
                "file": prop_file,
                "params": dict(params),
                "meta": dict(prop_meta),
                "screen_x": px,
                "screen_y": py,
                "zoom": sc,
                "zorder": zord,
            }
            store.nani_actors = cur
            if not visible:
                if renpy.showing(tag):
                    renpy.hide(tag)
                return True
            dur = 0.0
            try:
                dur = float(params.get("Duration") or 0.0)
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_actor._nani_handle_char: {!r}".format(_nani_error))
                dur = 0.0
            moved = (
                was_visible
                and prev_x is not None
                and prev_y is not None
                and prev_z is not None
                and (abs(px - prev_x) > 1 or abs(py - prev_y) > 1 or abs(sc - prev_z) > 0.01)
                and dur > 0.0
            )
            prop_mc = _nani_extract_tint_matrix(params.get("TintColor"), invert=bool(prop_meta.get("invert")))
            prop_rot = _nani_extract_rot_z(params)
            prop_trans_name = _nani_extract_trans_name(params)
            prop_mode = nani_transition_mode(prop_trans_name) if hasattr(store, "nani_transition_mode") else 0.0
            prop_fn = None
            prop_use_fade_in = False
            if moved:
                tr = Transform(function=_NaniCharMoveFunc(
                    prev_x, prev_y, prev_z,
                    px, py, sc, dur,
                    mc=prop_mc, x_anc=x_anc, y_anc=y_anc,
                ))
            else:
                if prop_mode in (1.0, 2.0, 3.0, 4.0, 5.0, 9.0) and dur > 0.0 and hasattr(store, "_NaniShaderWarpFunc"):
                    prop_use_fade_in = (not was_visible and dur > 1.5)
                    prop_fn = _NaniShaderWarpFunc(mode=prop_mode, dur=min(dur, 20.0), loop=False, strength=1.0, fade_in=prop_use_fade_in)
                prop_blur = store.nani_get_actor_blur(actor_id) if hasattr(store, "nani_get_actor_blur") else 0.0
                prop_tr_kw = {
                    "xpos": px, "ypos": py, "xanchor": x_anc, "yanchor": y_anc,
                    "zoom": 1.0, "xzoom": sc, "yzoom": sc,
                    "rotate": (prop_rot if abs(prop_rot) > 0.01 else None),
                    "blur": (prop_blur if prop_blur > 0.05 else None),
                    "matrixcolor": prop_mc,
                    "blend": str(prop_meta["blend"]) if prop_meta.get("blend") else "normal",
                    "alpha": float(prop_meta["alpha"]) if prop_meta.get("alpha") is not None else 1.0,
                }
                cur[actor_id]["base_tr_kw"] = {
                    "xpos": px, "ypos": py, "xanchor": x_anc, "yanchor": y_anc,
                    "zoom": 1.0, "xzoom": sc, "yzoom": sc,
                    "rotate": prop_tr_kw["rotate"],
                    "tint": params.get("TintColor") if str(params.get("TintColor") or "").upper() not in ("", "#FFFFFF", "#FFFFFFFF", "WHITE") else None,
                    "blend": prop_tr_kw["blend"],
                    "alpha": prop_tr_kw["alpha"],
                }
                store.nani_actors = cur
                prop_tr_kw["function"] = prop_fn
                tr = Transform(**prop_tr_kw)
            renpy.show(tag, what=Image(prop_file), zorder=zord, at_list=[tr])
            if not moved and dur > 0.0 and not was_visible and not prop_use_fade_in:
                tr_obj = nani_make_transition(prop_trans_name, min(dur, 1.5)) if hasattr(store, "nani_make_transition") else Dissolve(min(dur, 0.5))
                renpy.with_statement(tr_obj, paired=False)
            return True

        cur = dict(store.nani_actors or {})
        old_entry = cur.get(actor_id) or {}
        was_visible = bool(old_entry.get("visible", False)) and renpy.showing(actor_id.lower())
        prev_screen_x = old_entry.get("screen_x")
        prev_screen_y = old_entry.get("screen_y")
        prev_zoom = old_entry.get("zoom")
        prev = dict(old_entry or {"kind": "char", "visible": True, "pos": None, "alpha": 1.0})
        if appearance:
            prev["appearance"] = appearance
        if "Visible" in params:
            prev["visible"] = bool(params["Visible"])
        else:
            # In Naninovel, ModifyCharacter shows the character unless Visible=false.
            prev["visible"] = True
        if "ScenePosition" in params and isinstance(params["ScenePosition"], _PY_LIST):
            previous = prev.get("pos") or []
            update = params["ScenePosition"]
            prev["pos"] = [update[i] if i < len(update) and update[i] is not None else
                           previous[i] if i < len(previous) else None for i in range(max(len(previous),len(update)))]
        elif params.get("Position"):
            world = params["Position"]
            ppu = float(_nani_load_actor_rules().get("world_ppu", 100))
            coords = list(prev.get("pos") or []) + [None]*3
            for i, value in enumerate(world[:3]):
                if value is not None:
                    coords[i] = value if i == 2 else 50 + float(value)*100*ppu/(config.screen_width if i == 0 else config.screen_height)
            prev["pos"] = coords[:3]
        if params.get("Scale"):
            prev["scale"] = params["Scale"]
        pivots = _nani_load_actor_rules().get("character_pivots", {})
        anchor_y = 1.0 - float(pivots.get(actor_id.lower(), 0.0))
        anchor_x = _nani_load_actor_rules().get("pivot_x", {}).get(actor_id.lower(), 0.5)
        if "TintColor" in params:
            prev["tint"] = params["TintColor"]
        if "LookDirection" in params and params["LookDirection"]:
            prev["look"] = str(params["LookDirection"]).strip().lower()

        tag = actor_id.lower()
        if not prev.get("visible", True):
            cur[actor_id] = prev
            store.nani_actors = cur
            if renpy.showing(tag):
                renpy.hide(tag)
            return True

        # Prefer native high-res LayeredActor Composite when exported for this actor.
        # Apply expression incrementally onto prior active layers (matches Naninovel).
        prev_layers = old_entry.get("layers")
        layered_disp, unit_to_px, active_layers = _nani_select_layered_displayable(
            actor_id, appearance, prev_sel=prev_layers,
        )
        cx, cy, raw_scale = _nani_char_coords_and_scale(actor_id, prev.get("pos"), prev.get("scale"))
        if layered_disp is not None:
            # Exact Unity formula: (Sprite.rect.width / m_PixelsToUnits) * 100 * Scale / exported_canvas_px
            final_zoom = unit_to_px * raw_scale
            prev["layers"] = active_layers
        else:
            rules = _nani_load_actor_rules()
            base_sc = max(0.01, float(rules.get("default_char_scale", 1.0)))
            fb_zoom = float(rules.get("fallback_char_zoom", 1.0))
            world_ppu = float(rules.get("world_ppu", 100))
            pixel_ppu = rules.get("actor_ppu", {}).get(actor_id.lower(), world_ppu)
            final_zoom = fb_zoom * (raw_scale / base_sc) * world_ppu / pixel_ppu
        zord = _nani_calc_zorder(prev.get("pos"), default=int(old_entry.get("zorder", 10)))
        if not prev.get("pos") and not was_visible:
            for other_id, other in cur.items():
                if other_id != actor_id and other.get("visible") and other.get("kind") == "char" and (other.get("screen_x"), other.get("screen_y")) == (cx, cy):
                    nani_warn("SHARED_ACTOR_POSITION", ev_id, "%s and %s" % (actor_id, other_id))
        prev["screen_x"] = cx
        prev["screen_y"] = cy
        prev["zoom"] = final_zoom
        prev["zorder"] = zord
        cur[actor_id] = prev
        store.nani_actors = cur

        mc = None
        tint = str(prev.get("tint") or "").strip()
        if tint and tint.upper() not in ("#FFFFFF", "#FFFFFFFF", "WHITE"):
            try:
                mc = TintMatrix(tint)
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_actor._nani_handle_char: {!r}".format(_nani_error))
                mc = None

        dur = 0.0
        try:
            dur = float(params.get("Duration") or 0.0)
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_actor._nani_handle_char: {!r}".format(_nani_error))
            dur = 0.0

        moved = (
            was_visible
            and prev_screen_x is not None
            and prev_screen_y is not None
            and prev_zoom is not None
            and (abs(cx - prev_screen_x) > 1 or abs(cy - prev_screen_y) > 1 or abs(final_zoom - prev_zoom) > 0.01)
            and dur > 0.0
        )

        # Naninovel BakedLookDirection defaults to Left; flip horizontally when LookDirection=Right.
        flip_x = (str(prev.get("look") or "").lower() == "right")
        rot_sx, rot_sy, char_rot, char_edge_on = _nani_extract_euler_2d(params)
        char_xzoom = (-final_zoom if flip_x else final_zoom) * (-1.0 if rot_sx < 0.0 else 1.0) * (1.0 if char_edge_on else abs(rot_sx))
        char_yzoom = final_zoom * (-1.0 if rot_sy < 0.0 else 1.0) * (1.0 if char_edge_on else abs(rot_sy))
        char_blur = store.nani_get_actor_blur(actor_id) if hasattr(store, "nani_get_actor_blur") else 0.0
        char_trans_name = _nani_extract_trans_name(params)

        prev["base_tr_kw"] = {
            "xpos": cx, "ypos": cy, "xanchor": anchor_x, "yanchor": anchor_y,
            "zoom": 1.0,
            "xzoom": char_xzoom, "yzoom": char_yzoom,
            "rotate": (None if char_edge_on else (char_rot if abs(char_rot) > 0.01 else None)),
            "alpha": (0.0 if char_edge_on else 1.0),
            "tint": (tint if (tint and tint.upper() not in ("#FFFFFF", "#FFFFFFFF", "WHITE")) else None),
        }
        cur[actor_id] = prev
        store.nani_actors = cur

        if moved:
            single_tr = Transform(function=_NaniCharMoveFunc(
                prev_screen_x, prev_screen_y, prev_zoom,
                cx, cy, final_zoom, dur, mc=mc, flip_x=flip_x, x_anc=anchor_x, y_anc=anchor_y,
            ))
        else:
            single_tr = Transform(
                xpos=cx, ypos=cy, xanchor=anchor_x, yanchor=anchor_y,
                zoom=1.0,
                xzoom=char_xzoom, yzoom=char_yzoom,
                rotate=(None if char_edge_on else (char_rot if abs(char_rot) > 0.01 else None)),
                blur=(char_blur if char_blur > 0.05 else None),
                alpha=(0.0 if char_edge_on else 1.0),
                matrixcolor=(mc if mc is not None else IdentityMatrix()),
            )

        if layered_disp is not None:
            renpy.show(tag, what=layered_disp, zorder=zord, at_list=[single_tr])
            if not moved and dur > 0.0 and not was_visible:
                tr_obj = nani_make_transition(char_trans_name, min(dur, 1.0)) if hasattr(store, "nani_make_transition") else Dissolve(min(dur, 0.5))
                renpy.with_statement(tr_obj, paired=False)
            return True

        img_name = None
        if character_sprite:
            img_name, _ = _nani_resolve_prop_file(actor_id, prev.get("appearance", ""))
        if not img_name:
            img_name = _nani_resolve_actor_img(actor_id, prev.get("appearance", ""), prev.get("tint", "#FFFFFF"))
        if img_name:
            if renpy.loadable(img_name):
                renpy.show(tag, what=Image(img_name), zorder=zord, at_list=[single_tr])
            else:
                renpy.show(img_name, tag=tag, zorder=zord, at_list=[single_tr])
            if not moved and dur > 0.0 and not was_visible:
                tr_obj = nani_make_transition(char_trans_name, min(dur, 1.0)) if hasattr(store, "nani_make_transition") else Dissolve(min(dur, 0.5))
                renpy.with_statement(tr_obj, paired=False)
        else:
            nani_warn("UNMAPPED_ACTOR", ev_id, "{}:{}".format(actor_id, prev.get("appearance", "")))
        return True

    def _nani_handle_animate_actor(params, ev_id, line):
        ids = params.get("ActorIds") or ([params.get("Id")] if params.get("Id") else [])
        if not isinstance(ids, _PY_LIST):
            ids = [ids]
        loop = bool(params.get("Loop", False))
        dur_raw = str(params.get("Duration") or "3.0")
        try:
            period = sum(float(x) for x in dur_raw.split("|") if x.strip()) or 4.0
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_actor._nani_handle_animate_actor: {!r}".format(_nani_error))
            period = 4.0
        y_raw = str(params.get("ScenePositionY") or "")
        ys = []
        y_amp = 0.0
        if "|" in y_raw:
            try:
                ys = [float(x) for x in y_raw.split("|") if x.strip()]
                if len(ys) >= 2:
                    y_amp = abs(ys[0] - ys[1]) * 3.5
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_actor._nani_handle_animate_actor: {!r}".format(_nani_error))
                y_amp = 16.0
        x_raw = str(params.get("ScenePositionX") or "")
        x_amp = 0.0
        if "|" in x_raw:
            try:
                xs = [float(x) for x in x_raw.split("|") if x.strip()]
                if len(xs) >= 2:
                    x_amp = abs(xs[0] - xs[1]) * 12.0
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_actor._nani_handle_animate_actor: {!r}".format(_nani_error))
                x_amp = 6.0
        pulse_sat = "Saturate" in str(params.get("Transition") or "")
        app_raw = str(params.get("Appearance") or "")
        durs = []
        for x in dur_raw.split("|"):
            if x.strip():
                try:
                    durs.append(max(0.08, float(x)))
                except Exception as _nani_error:
                    renpy.log("[NANI_WARN] nani_actor._nani_handle_animate_actor: {!r}".format(_nani_error))
                    durs.append(0.5)

        for aid in ids:
            if not aid:
                continue
            key = str(aid).strip()
            tag = key.lower()
            st = (store.nani_actors or {}).get(key) or {}
            pfile = st.get("file")
            pmeta = st.get("meta") or {}
            pparams = st.get("params") or {}
            is_bg_target = (key in _NANI_BASES)
            if not pfile:
                cand_app = app_raw.split("|")[0].strip() if app_raw else ""
                pfile, pmeta = _nani_resolve_prop_file(key, cand_app)
            if not pfile:
                cand_app = app_raw.split("|")[0].strip() if app_raw else ""
                bg_f, bg_m = _nani_resolve_bg_file(cand_app, key)
                if bg_f:
                    pfile, pmeta = bg_f, bg_m
                    is_bg_target = is_bg_target or (key in _NANI_BASES)
                elif is_bg_target and getattr(store, "nani_main_bg", None):
                    pfile, pmeta = store.nani_main_bg
            if pfile and renpy.loadable(pfile):
                # Support optional Scale & PositionZ keyframes in AnimateActor.
                eff_params = dict(pparams)
                sc_raw = str(params.get("Scale") or "").strip()
                sc_vals = []
                if sc_raw:
                    try:
                        sc_vals = [float(x) for x in sc_raw.split("|") if x.strip()]
                        if sc_vals:
                            eff_params["Scale"] = [sc_vals[0] if (not loop and len(sc_vals) >= 2) else sc_vals[-1]]
                    except Exception as _nani_error:
                        renpy.log("[NANI_WARN] nani_actor._nani_handle_animate_actor: {!r}".format(_nani_error))
                        sc_vals = []
                pz_raw = str(params.get("PositionZ") or "").strip()
                if pz_raw:
                    try:
                        pz_vals = [float(x) for x in pz_raw.split("|") if x.strip()]
                        if pz_vals:
                            pos_cur = list(eff_params.get("ScenePosition") or [50.0, 50.0, 0.0])
                            while len(pos_cur) < 3:
                                pos_cur.append(0.0)
                            pos_cur[2] = pz_vals[-1]
                            eff_params["ScenePosition"] = pos_cur
                    except Exception as _nani_error:
                        renpy.log("[NANI_WARN] nani_actor._nani_handle_animate_actor: {!r}".format(_nani_error))

                # Build full-duration GLSL shader cycle when Appearance has `|` and Transition specifies shader FX.
                disp = Image(pfile)
                trans_raw = str(params.get("Transition") or "")
                trans_parts = [x.strip() for x in trans_raw.split("|") if x.strip()]
                if "|" in app_raw:
                    frames = []
                    frame_files = []
                    for a in app_raw.split("|"):
                        a = a.strip()
                        if not a:
                            continue
                        f_rel, _ = _nani_resolve_prop_file(key, a)
                        if not f_rel:
                            f_rel, _ = _nani_resolve_bg_file(a, key)
                        if f_rel and renpy.loadable(f_rel):
                            frames.append(Image(f_rel))
                            frame_files.append(f_rel)
                    if len(frames) >= 2:
                        if hasattr(store, "nani_transition_mode") and hasattr(store, "_NaniShaderCycleDisplayable"):
                            modes = [nani_transition_mode(tp) for tp in trans_parts] or [0.0]
                            # Detect byte-identical frame pairs to avoid 0.75 alpha dip flicker.
                            f_hashes = []
                            import hashlib as _nani_hl
                            for ff in frame_files:
                                try:
                                    with renpy.open_file(ff) as fh:
                                        f_hashes.append(_nani_hl.md5(fh.read()).digest())
                                except Exception as _nani_error:
                                    renpy.log("[NANI_WARN] nani_actor._nani_handle_animate_actor: {!r}".format(_nani_error))
                                    f_hashes.append(ff)
                            same_pairs = [
                                f_hashes[i] == f_hashes[(i + 1) % len(f_hashes)]
                                for i in range(len(f_hashes))
                            ]
                            disp = _NaniShaderCycleDisplayable(
                                frames, modes, durs or [1.0], loop=loop, strength=1.0, same_pairs=same_pairs,
                            )
                        else:
                            ta_args = []
                            for idx, fr in enumerate(frames):
                                d = durs[idx % len(durs)] if durs else 0.5
                                ta_args.extend([fr, d, Dissolve(min(0.18, d * 0.4))])
                            disp = renpy.display.anim.TransitionAnimation(*ta_args)
                if is_bg_target:
                    bg_anim = Transform(function=_NaniAnimFunc(
                        y_amp=y_amp, x_amp=x_amp, period=period, loop=loop,
                        pulse_sat=pulse_sat, invert=bool(pmeta.get("invert")),
                    ))
                    at_list = ([store.bg_wide] if (pmeta.get("wide") and hasattr(store, "bg_wide")) else []) + [bg_anim]
                    anim_bg_z = _nani_calc_zorder(eff_params.get("ScenePosition"), default=int(st.get("zorder", pmeta.get("zorder", -1))))
                    renpy.show("bg", what=disp, zorder=anim_bg_z, at_list=at_list)
                else:
                    # Keep motion on the placement transform so show cannot inherit scale twice.
                    y_track = None
                    y_lerp = None
                    s_lerp = None
                    pos = eff_params.get("ScenePosition") or []
                    if len(ys) >= 2 and len(pos) >= 2 and pos[1] is not None:
                        y0 = float(pos[1])
                        unit = config.screen_height / 100.0
                        if loop and len(ys) == len(durs) == 2:
                            y_track = ((y0 - ys[0]) * unit, (y0 - ys[1]) * unit, durs[0], durs[1])
                        elif not loop:
                            y_lerp = ((y0 - ys[0]) * unit, (y0 - ys[-1]) * unit)
                    if not loop and len(sc_vals) >= 2:
                        s_lerp = (sc_vals[0], sc_vals[-1])
                    anim_meta = dict(pmeta)
                    if st.get("kind") == "bg_overlay":
                        anim_meta.setdefault("pivot", [0.5, 0.5])
                    # Keep an active bg_overlay tween running when AnimateActor updates the layer.
                    # only drives shader cycling on the displayable itself.
                    active_tween = st.get("tween_fn") if st.get("kind") == "bg_overlay" else None
                    has_motion = bool(y_amp or x_amp or pulse_sat or y_track or y_lerp or s_lerp)
                    if active_tween is not None and not has_motion:
                        base_tr = Transform(function=active_tween)
                    else:
                        base_tr = _nani_prop_transform(eff_params, anim_meta, function=_NaniAnimFunc(
                            y_amp=y_amp, x_amp=x_amp, period=period, loop=loop,
                            pulse_sat=pulse_sat, y_track=y_track, y_lerp=y_lerp, s_lerp=s_lerp))
                    zord = _nani_calc_zorder(eff_params.get("ScenePosition"), default=int(st.get("zorder", 10)))
                    renpy.show(tag, what=disp, zorder=zord, at_list=[base_tr] + _nani_meta_transforms(pmeta))
            else:
                nani_warn("UNIMPLEMENTED_ANIM", ev_id, "{} {}".format(key, list(params.keys())))
        return True

    def _nani_hide_tag(tag, dur=0.0):
        """Hide a showing tag, using a non-blocking alpha fade when Duration > 0."""
        if not renpy.showing(tag):
            return
        if dur > 0.05 and hasattr(store, "_NaniFadeOutFunc"):
            try:
                disp = renpy.game.context().scene_lists.get_displayable_by_tag("master", tag)
                if disp is not None:
                    # Preserve existing transform/position and fade alpha smoothly without resetting anchor.
                    renpy.show(tag, what=disp, at_list=[Transform(function=_NaniFadeOutFunc(dur=dur))])
                    return
                nani_warn("MISSING_DISPLAYABLE", "HideActors", "tag={} (no active displayable for fade)".format(tag))
            except Exception as exc:
                nani_warn("HIDE_FADE_ERROR", "HideActors", "tag={} {!r}".format(tag, exc))
        renpy.hide(tag)

    def _nani_handle_hide_actors(params, ev_id, line):
        ids = params.get("ActorIds") or []
        if not isinstance(ids, _PY_LIST):
            ids = [ids]
        dur = 0.0
        try:
            dur = float(params.get("Duration") or 0.0)
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_actor._nani_handle_hide_actors: {!r}".format(_nani_error))
            dur = 0.0
        cur = dict(store.nani_actors or {})
        for aid in ids:
            if not aid:
                continue
            key = str(aid).strip()
            if key in _NANI_BASES and key != "MainBackground":
                tag = key.lower()
                _nani_hide_tag(tag, dur)
                if key in cur:
                    st = dict(cur[key])
                    st["visible"] = False
                    cur[key] = st
                main_bg = getattr(store, "nani_main_bg", None)
                if main_bg and renpy.loadable(main_bg[0]):
                    mm = main_bg[1] if len(main_bg) >= 2 and isinstance(main_bg[1], _PY_DICT) else {}
                    moff = mm.get("offset") or [0, 0]
                    cover_z = float(mm.get("scale") or 0.0)
                    if cover_z <= 0.0:
                        cover_z = _nani_bg_cover_zoom(mm)
                    restore_tr = Transform(
                        xalign=0.5, yalign=0.5,
                        xoffset=int(moff[0]) if len(moff) >= 1 else 0,
                        yoffset=int(moff[1]) if len(moff) >= 2 else 0,
                        zoom=cover_z, xzoom=1.0, yzoom=1.0,
                        matrixcolor=InvertMatrix(1.0) if mm.get("invert") else IdentityMatrix(),
                        blend=str(mm["blend"]) if mm.get("blend") else "normal",
                        alpha=float(mm["alpha"]) if mm.get("alpha") is not None else 1.0,
                    )
                    renpy.show("bg", what=Image(main_bg[0]), zorder=int(mm.get("zorder", -1)), at_list=[restore_tr])
                continue
            if key in cur:
                st = dict(cur[key])
                st["visible"] = False
                cur[key] = st
                if st.get("video_channel"):
                    try:
                        renpy.music.stop(channel=st["video_channel"], fadeout=0.0)
                    except Exception as _nani_error:
                        renpy.log("[NANI_WARN] nani_actor._nani_handle_hide_actors: {!r}".format(_nani_error))
            if hasattr(store, "nani_clear_blur"):
                store.nani_clear_blur(key)
            _nani_hide_tag(key.lower(), dur)
        store.nani_actors = cur
        return True

    def _nani_handle_hide_all_chars(params, ev_id, line):
        cur = dict(store.nani_actors or {})
        for key, val in list(cur.items()):
            if val.get("kind") == "char":
                st = dict(val)
                st["visible"] = False
                cur[key] = st
                tag = key.lower()
                if renpy.showing(tag):
                    renpy.hide(tag)
                if hasattr(store, "nani_clear_blur"):
                    store.nani_clear_blur(key)
        for known in list(NANI_ACTOR_DEFAULT.keys()) + list(_nani_load_actor_rules().get("extra_hide_tags") or []):
            tag = known.lower()
            if renpy.showing(tag):
                renpy.hide(tag)
        store.nani_actors = cur
        return True

    def _nani_handle_hide_all_actors(params, ev_id, line):
        cur = store.nani_actors or {}
        for key in list(cur.keys()):
            tag = str(key).strip().lower()
            if tag and renpy.showing(tag):
                renpy.hide(tag)
        for _mch in _NANI_MOVIE_CHANNELS:
            try:
                renpy.music.stop(channel=_mch, fadeout=0.0)
            except Exception as _nani_error:
                renpy.log("[NANI_WARN] nani_actor._nani_handle_hide_all_actors: {!r}".format(_nani_error))
        for known in (
            list(NANI_ACTOR_DEFAULT.keys())
            + list(_nani_load_actor_rules().get("extra_hide_tags") or [])
            + [k for k in (_nani_load_actor_rules().get("base_bg_targets") or []) if k != "MainBackground"]
        ):
            tag = known.lower()
            if renpy.showing(tag):
                renpy.hide(tag)
        if hasattr(store, "nani_clear_blur"):
            store.nani_clear_blur(None)
        store.nani_actors = {}
        return True

    def _nani_handle_show_actors(params, ev_id, line):
        ids = params.get("ActorIds") or []
        if not isinstance(ids, _PY_LIST):
            ids = [ids]
        cur = dict(store.nani_actors or {})
        for aid in ids:
            if not aid:
                continue
            key = str(aid).strip()
            st = dict(cur.get(key) or {"kind": "char"})
            st["visible"] = True
            cur[key] = st
        store.nani_actors = cur
        return True

    nani_register("ModifyBackground", _nani_handle_bg)
    nani_register("ModifyCharacter", _nani_handle_char)
    nani_register("AnimateActor", _nani_handle_animate_actor)
    nani_register("HideActors", _nani_handle_hide_actors)
    nani_register("HideAllCharacters", _nani_handle_hide_all_chars)
    nani_register("HideAllActors", _nani_handle_hide_all_actors)
    nani_register("ShowActors", _nani_handle_show_actors)
