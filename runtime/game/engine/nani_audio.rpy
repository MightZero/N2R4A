## Event-Driven Scene Engine — Audio Adapter (`PlayBgm`/`StopBgm`/`PlaySfx`/`StopSfx`)
##
## Resolves all 444 exported Unity AudioClips from `data/unity_audio_index.json`
## (case-insensitive) with fallback to `asset_manifest.json` and `BGM_INFO`/`SFX_INFO`.

default amb_layers = {}
default amb_rr = 0
init -1 python:
    AMB_CHANNELS = tuple("nani_amb_{}".format(i) for i in range(6))
    for _amb in AMB_CHANNELS:
        renpy.music.register_channel(_amb, mixer="sfx", loop=True)

    def stop_ambience():
        for channel in AMB_CHANNELS:
            renpy.music.stop(channel=channel)
        store.amb_layers = {}

    def stop_sfx(name):
        layers = dict(store.amb_layers)
        channel = layers.pop(name, "sound")
        store.amb_layers = layers
        renpy.music.stop(channel=channel)

    import random as _nani_random

    _NANI_AUDIO_INDEX = None

    def _nani_audio_rules():
        if hasattr(store, "_nani_load_actor_rules"):
            return store._nani_load_actor_rules()
        return {}

    _NANI_SFX_ALIASES = dict(_nani_audio_rules().get("sfx_aliases") or {})
    NANI_BGM_MAP = dict(_nani_audio_rules().get("bgm_map") or {})

    def _nani_load_audio_index():
        global _NANI_AUDIO_INDEX
        if _NANI_AUDIO_INDEX is not None:
            return _NANI_AUDIO_INDEX
        try:
            with renpy.open_file("data/unity_audio_index.json", encoding="utf-8") as f:
                _NANI_AUDIO_INDEX = json.load(f)
        except Exception as _nani_error:
            renpy.log("[NANI_WARN] nani_audio._nani_load_audio_index: {!r}".format(_nani_error))
            _NANI_AUDIO_INDEX = {}
        return _NANI_AUDIO_INDEX

    def _nani_eval_audio_expr(val):
        if isinstance(val, _PY_DICT):
            raw = str(val.get("expr") or "").strip()
        else:
            raw = str(val or "").strip()
        if "{Random(" in raw:
            def _sub_rand(m):
                try:
                    lo, hi = int(m.group(1)), int(m.group(2))
                    return str(_nani_random.randint(lo, hi))
                except Exception as _nani_error:
                    renpy.log("[NANI_WARN] nani_audio._sub_rand: {!r}".format(_nani_error))
                    return m.group(1)
            raw = re.sub(r"\{Random\(\s*(-?\d+)\s*,\s*(-?\d+)\s*\)\}", _sub_rand, raw)
        return raw

    def _nani_resolve_audio(name):
        idx = _nani_load_audio_index()
        low = (name or "").strip().lower()
        low = _NANI_SFX_ALIASES.get(low, low)
        rel = idx.get(low)
        if rel and renpy.loadable(rel):
            return rel
        return None

    def _nani_handle_play_bgm(params, ev_id, line):
        path = params.get("BgmPath") or params.get("Path") or ""
        if not isinstance(path, str) or not path.strip():
            return False
        name = path.strip()
        fade = float(params.get("FadeInDuration", 0.5) or 0.0)
        vol = float(params.get("Volume", 1.0))
        loop = bool(params.get("Loop", True))
        bgm_map = getattr(store, "BGM_INFO", None) or {}
        manifest_bgm = (_nani_load_manifest().get("bgm") or {}) if hasattr(store, "_nani_load_manifest") else {}
        audio_path = (
            bgm_map.get(name)
            or manifest_bgm.get(name)
            or NANI_BGM_MAP.get(name)
            or _nani_resolve_audio(name)
        )
        if audio_path:
            renpy.music.play(audio_path, channel="music", loop=loop, fadein=fade, relative_volume=vol, if_changed=True)
        else:
            nani_warn("UNMAPPED_BGM", ev_id, name)
        return True

    def _nani_handle_stop_bgm(params, ev_id, line):
        fade = float(params.get("FadeOutDuration", 0.8) or 0.0)
        renpy.music.stop(channel="music", fadeout=fade)
        return True

    def _nani_handle_play_sfx(params, ev_id, line):
        raw_path = params.get("SfxPath") or params.get("Path") or ""
        name = _nani_eval_audio_expr(raw_path)
        if not name:
            return False
        vol = float(params.get("Volume", 1.0))
        loop = bool(params.get("Loop", False))
        fade = float(params.get("FadeInDuration", 0.0) or 0.0)
        sfx_map = getattr(store, "SFX_INFO", None) or {}
        if name in sfx_map and hasattr(store, "play_sfx"):
            store.play_sfx(name)
            return True
        audio_path = _nani_resolve_audio(name)
        if audio_path:
            if loop:
                amb_chs = getattr(store, "AMB_CHANNELS", None) or []
                amb_layers = dict(getattr(store, "amb_layers", None) or {})
                if amb_chs:
                    free = [c for c in amb_chs if c not in amb_layers]
                    if free:
                        ch = free[0]
                    else:
                        rr = int(getattr(store, "amb_rr", 0) or 0)
                        ch = amb_chs[rr % len(amb_chs)]
                        store.amb_rr = rr + 1
                    amb_layers = {k:v for k,v in amb_layers.items() if v != ch}
                    amb_layers[name] = ch
                    store.amb_layers = amb_layers
                else:
                    ch = "sound"
            else:
                ch = "audio" if params.get("Additive") else "sound"
            renpy.music.play(audio_path, channel=ch, loop=loop, fadein=fade, relative_volume=min(1.0, max(0.0, vol)))
            return True
        nani_warn("UNMAPPED_SFX", ev_id, name)
        return True

    def _nani_handle_stop_sfx(params, ev_id, line):
        path = params.get("SfxPath") or params.get("Path") or ""
        fade = float(params.get("FadeOutDuration", 0.3) or 0.0)
        if isinstance(path, str) and path.strip() and hasattr(store, "stop_sfx"):
            store.stop_sfx(path.strip())
        elif hasattr(store, "stop_ambience"):
            store.stop_ambience()
        else:
            renpy.music.stop(channel="sound", fadeout=fade)
        return True

    nani_register("PlayBgm", _nani_handle_play_bgm)
    nani_register("StopBgm", _nani_handle_stop_bgm)
    nani_register("PlaySfx", _nani_handle_play_sfx)
    nani_register("StopSfx", _nani_handle_stop_sfx)
