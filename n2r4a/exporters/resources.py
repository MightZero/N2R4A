from pathlib import Path
import json
import logging
from .videos import _probe_video, _safe_slug
from .unity_assets import _save_image


def export_resources(DATA_DIR, GAME_DIR, cfg, *, want_audio=True, want_unlockables=True):
    import subprocess
    import UnityPy

    UNITY3D_PATH = DATA_DIR / "data.unity3d"
    GM_PATH = DATA_DIR / "globalgamemanagers"
    RES_PATH = DATA_DIR / "resources.assets"
    if not UNITY3D_PATH.exists() and not RES_PATH.exists():
        return {}, []

    BG_OUT = GAME_DIR / "images" / "backgrounds" / "unity_res"
    PROP_OUT = GAME_DIR / "images" / "props" / "unity_res"
    UNL_OUT = GAME_DIR / "images" / "unlockables" / "unity_res"
    AUD_OUT = GAME_DIR / "audio" / "unity_res"
    VIDEO_OUT = GAME_DIR / "video" / "unity_res"
    BG_IDX_PATH = GAME_DIR / "data" / "unity_bgs_index.json"
    PROP_IDX_PATH = GAME_DIR / "data" / "unity_props_index.json"
    UNL_IDX_PATH = GAME_DIR / "data" / "unity_unlockables_index.json"
    AUD_IDX_PATH = GAME_DIR / "data" / "unity_audio_index.json"
    VID_IDX_PATH = GAME_DIR / "data" / "unity_videos_index.json"
    (GAME_DIR / "data").mkdir(parents=True, exist_ok=True)

    bgs_idx = json.loads(BG_IDX_PATH.read_text(encoding="utf-8")) if BG_IDX_PATH.exists() else {}
    props_idx = json.loads(PROP_IDX_PATH.read_text(encoding="utf-8")) if PROP_IDX_PATH.exists() else {}
    unl_idx = json.loads(UNL_IDX_PATH.read_text(encoding="utf-8")) if UNL_IDX_PATH.exists() else {}
    aud_idx = json.loads(AUD_IDX_PATH.read_text(encoding="utf-8")) if AUD_IDX_PATH.exists() else {}
    vids_raw = json.loads(VID_IDX_PATH.read_text(encoding="utf-8")) if VID_IDX_PATH.exists() else {"videos": {}}
    vids_idx = vids_raw.get("videos") if isinstance(vids_raw, dict) and "videos" in vids_raw else vids_raw

    # Single-file builds put ResourceManager inside data.unity3d; split builds put it in globalgamemanagers.
    rm_source = UNITY3D_PATH if UNITY3D_PATH.exists() else (GM_PATH if GM_PATH.exists() else RES_PATH)
    logging.debug(f"Loading ResourceManager from {rm_source} ...")
    rm_env = UnityPy.load(str(rm_source))
    res_env = rm_env if UNITY3D_PATH.exists() else UnityPy.load(str(RES_PATH))

    rm_entries: list[tuple[str, int, int]] = []
    script_keys: list[str] = []
    res_objs: dict[int, object] = {}

    rm_prefixes = ["naninovel/backgrounds/", "naninovel/characters/"]
    if want_audio:
        rm_prefixes.append("naninovel/audio/")
    if want_unlockables:
        rm_prefixes.append("naninovel/unlockables/")

    for obj in rm_env.objects:
        if obj.type.name == "ResourceManager":
            t = obj.read_typetree()
            for k, v in t.get("m_Container", []):
                kl = k.lower()
                if kl.startswith("naninovel/scripts/"):
                    script_keys.append(k)
                elif any(kl.startswith(pref) for pref in rm_prefixes):
                    rm_entries.append((k, int(v.get("m_FileID", 0)), int(v.get("m_PathID", 0))))

    # Map resources.assets objects by path_id
    for f_key, sf in res_env.files.items():
        if "resources.assets" in str(f_key).lower():
            for pid, obj in sf.objects.items():
                res_objs[int(pid)] = obj

    if not res_objs:
        for obj in res_env.objects:
            if obj.assets_file and "resources.assets" in str(obj.assets_file.name).lower():
                res_objs[int(obj.path_id)] = obj

    logging.debug(f"Found {len(rm_entries)} RM entries, {len(res_objs)} objects in resources.assets")

    # Group RM entries by key (a sprite entry often has both Texture2D and Sprite path_ids)
    by_key: dict[str, list[int]] = {}
    for k, fid, pid in rm_entries:
        by_key.setdefault(k, []).append(pid)

    added_bg = 0
    added_prop = 0
    added_unl = 0
    added_aud = 0
    added_vid = 0
    skipped_existing = 0
    failed = []

    for rm_key in sorted(by_key):
        parts = rm_key.split("/")
        if len(parts) < 3:
            failed.append((rm_key, "invalid_resource_path"))
            continue
        kind = parts[1].lower()
        if kind in ("audio", "unlockables"):
            actor = kind
            app = "/".join(parts[2:]).lower()
            idx_key = app if kind == "audio" else f"{actor}|{app}"
        else:
            if len(parts) < 4:
                failed.append((rm_key, "missing_appearance"))
                continue
            actor = parts[2].lower()
            app = "/".join(parts[3:]).lower()
            idx_key = f"{actor}|{app}"

        objs = [res_objs[pid] for pid in by_key[rm_key] if pid in res_objs]
        if not objs:
            failed.append((rm_key, "no_obj_in_resources"))
            continue

        if kind == "audio":
            if idx_key in aud_idx and (GAME_DIR / aud_idx[idx_key]).exists():
                skipped_existing += 1
                continue
            clip_obj = next((o for o in objs if o.type.name == "AudioClip"), None)
            if not clip_obj:
                continue
            try:
                clip = clip_obj.read()
                samples = clip.samples or {}
                if not samples:
                    failed.append((rm_key, "empty_audio_samples"))
                    continue
                AUD_OUT.mkdir(parents=True, exist_ok=True)
                dest = AUD_OUT / f"{_safe_slug(app)}.ogg"
                proc = subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-i", "pipe:0", "-c:a", "libvorbis",
                     "-q:a", str(cfg.export.get("audio_quality", 5)), str(dest)],
                    input=next(iter(samples.values())),
                    capture_output=True,
                )
                if proc.returncode:
                    raise ValueError(proc.stderr.decode(errors="replace"))
                aud_idx[idx_key] = dest.relative_to(GAME_DIR).as_posix()
                added_aud += 1
            except Exception as exc:
                failed.append((rm_key, f"aud_err:{exc}"))
            continue

        has_vc = any(o.type.name == "VideoClip" for o in objs)
        if has_vc:
            if idx_key in vids_idx and (GAME_DIR / vids_idx[idx_key]["file"]).exists():
                skipped_existing += 1
                continue
            vc_obj = next(o for o in objs if o.type.name == "VideoClip")
            try:
                vc = vc_obj.read()
                res_info = getattr(vc, "m_ExternalResources", None)
                if not res_info or not res_info.m_Size:
                    failed.append((rm_key, "empty_video_external_res"))
                    continue
                src_name = Path(res_info.m_Source).name
                src_path = DATA_DIR / src_name
                if not src_path.exists():
                    failed.append((rm_key, f"missing_source:{src_name}"))
                    continue
                out_dir = VIDEO_OUT / _safe_slug(actor)
                out_dir.mkdir(parents=True, exist_ok=True)
                out_path = out_dir / f"{_safe_slug(app)}.webm"
                with open(src_path, "rb") as sf_in:
                    sf_in.seek(int(res_info.m_Offset))
                    data = sf_in.read(int(res_info.m_Size))
                out_path.write_bytes(data)
                rw, rh, codec = _probe_video(out_path)
                side_mask = (rh > 0 and rw >= rh * 3)
                disp_w = rw // 2 if side_mask else rw
                is_loop = ("noloop" not in idx_key)
                rel = out_path.relative_to(GAME_DIR).as_posix()
                vids_idx[idx_key] = {
                    "file": rel,
                    "side_mask": side_mask,
                    "loop": is_loop,
                    "size": [disp_w, rh],
                    "raw_size": [rw, rh],
                    "codec": codec,
                }
                added_vid += 1
                logging.debug(f"  [VID] {idx_key} -> {rel} ({disp_w}x{rh}, side_mask={side_mask}, loop={is_loop}, {codec})")
            except Exception as exc:
                failed.append((rm_key, f"vid_err:{exc}"))
            continue

        # Image entry (Sprite or Texture2D)
        if kind == "backgrounds":
            target_idx = bgs_idx
            out_base = BG_OUT
        elif kind == "unlockables":
            target_idx = unl_idx
            out_base = UNL_OUT
        else:
            target_idx = props_idx
            out_base = PROP_OUT
        if idx_key in target_idx and (GAME_DIR / target_idx[idx_key]["file"]).exists():
            skipped_existing += 1
            continue

        # Prefer Texture2D directly for native canvas dimensions, else Sprite
        tex_obj = next((o for o in objs if o.type.name == "Texture2D"), None)
        spr_obj = next((o for o in objs if o.type.name == "Sprite"), None)
        pick = tex_obj or spr_obj
        if not pick:
            failed.append((rm_key, f"unsupported_types:{[o.type.name for o in objs]}"))
            continue

        try:
            d = pick.read()
            pil_img = d.image
            out_path = out_base / _safe_slug(actor) / f"{_safe_slug(app)}.avif"
            out_path = _save_image(pil_img, out_path, cfg.export.get("image_format", "avif"), cfg.export.get("image_quality", 70))
            w, h = pil_img.size
            has_alpha = "A" in pil_img.getbands()
            rel = out_path.relative_to(GAME_DIR).as_posix()
            if kind == "backgrounds":
                target_idx[idx_key] = {
                    "file": rel,
                    "size": [w, h],
                    "wide": (w > cfg.design_resolution[0] or h > cfg.design_resolution[1]),
                    "has_alpha": has_alpha,
                }
                added_bg += 1
                logging.debug(f"  [BG]  {idx_key} -> {rel} ({w}x{h}, alpha={has_alpha})")
            elif kind == "unlockables":
                target_idx[idx_key] = {
                    "file": rel,
                    "size": [w, h],
                    "has_alpha": has_alpha,
                }
                added_unl += 1
                logging.debug(f"  [UNL] {idx_key} -> {rel} ({w}x{h}, alpha={has_alpha})")
            else:
                target_idx[idx_key] = {
                    "file": rel,
                    "size": [w, h],
                    "pivot": [0.5, 0.5],
                    "has_alpha": has_alpha,
                }
                added_prop += 1
                logging.debug(f"  [PRP] {idx_key} -> {rel} ({w}x{h}, alpha={has_alpha})")
        except Exception as exc:
            failed.append((rm_key, f"img_err:{exc}"))

    BG_IDX_PATH.write_text(json.dumps(bgs_idx, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    PROP_IDX_PATH.write_text(json.dumps(props_idx, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    if want_unlockables or UNL_IDX_PATH.exists():
        UNL_IDX_PATH.write_text(json.dumps(unl_idx, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    if want_audio or AUD_IDX_PATH.exists():
        AUD_IDX_PATH.write_text(json.dumps(aud_idx, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    if isinstance(vids_raw, dict) and "videos" in vids_raw:
        vids_raw["count"] = len(vids_idx)
        vids_raw["videos"] = dict(sorted(vids_idx.items()))
        VID_IDX_PATH.write_text(json.dumps(vids_raw, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        VID_IDX_PATH.write_text(json.dumps(dict(sorted(vids_idx.items())), ensure_ascii=False, indent=2), encoding="utf-8")

    return dict(
        resource_bgs=added_bg,
        resource_props=added_prop,
        resource_audio=added_aud,
        resource_unlockables=added_unl,
        resource_videos=added_vid,
        resource_scripts_found=len(script_keys),
    ), failed
