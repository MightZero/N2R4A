## Shared library, progress and media services. Profiles supply keys and presentation.
init 0 python:
    def nani_progress(key):
        return int(getattr(persistent, key, None) or 0)

    def nani_complete(key, index):
        if index > nani_progress(key):
            setattr(persistent, key, int(index))
            renpy.save_persistent()
        return nani_progress(key)

    def nani_progress_stage(key, thresholds):
        return sum(nani_progress(key) >= threshold for threshold in thresholds)

    def nani_chapter_entries(rows, progress_key):
        limit = nani_progress(progress_key) + 1
        return [(title, target, i <= limit and renpy.has_label(target))
                for i,(title,target) in enumerate(rows,1)]

    def nani_library_key(value):
        return str(value).lower().replace("|", "/").removeprefix("unlockables/")

    def nani_is_open(key):
        return nani_library_key(key) in {nani_library_key(i) for i in persistent.nani_unlocked or []}

    def nani_gallery_entries(prefix="", extras=None, unlocked_only=False):
        items = {}
        if renpy.loadable("data/unity_unlockables_index.json"):
            with renpy.open_file("data/unity_unlockables_index.json", encoding="utf8") as f:
                items = json.load(f)
        else:
            nani_warn("MISSING_INDEX", "gallery", "unity_unlockables_index.json")
        items.update(extras or {})
        result = []
        for raw, row in sorted(items.items()):
            key = nani_library_key(raw)
            if not key.startswith(prefix) or (unlocked_only and not nani_is_open(key)):
                continue
            path = row.get("file")
            if path and renpy.loadable(path):
                result.append((key,path))
            else:
                nani_warn("MISSING_GALLERY_ENTRY", key, path or "")
        return result

    def _nani_play_movie(params, eid, line):
        key = params.get("MovieName") or params.get("Path")
        if isinstance(key, _PY_DICT):
            key = key.get("expr")
        if not key:
            return False
        key = _nani_load_actor_rules().get("movie_aliases", {}).get(key, key)
        videos = _nani_load_unity_videos()
        matches = [v.get("file") for k,v in videos.items() if k.lower() == key.lower()]
        if not matches:
            matches = [v.get("file") for k,v in videos.items() if nani_library_key(k).split("/")[-1] == key.lower()]
        if len(matches) != 1 or not matches[0] or not renpy.loadable(matches[0]):
            nani_warn("UNRESOLVED_MOVIE", eid, key)
            return False
        renpy.movie_cutscene(matches[0])
        return True

    nani_register("PlayMovie", _nani_play_movie)
    nani_register("PlaySfxFast", _nani_handle_play_sfx)

screen nani_gallery_pages(entries, empty_text, previous_text, next_text, return_text):
    default page = 0
    add Solid("#101521")
    if entries:
        add entries[page] fit "contain" xysize (config.screen_width, config.screen_height-100)
    else:
        text empty_text align (0.5, 0.5)
    hbox:
        align (0.5, 0.97)
        spacing 40
        if entries:
            textbutton previous_text action SetScreenVariable("page", (page-1) % len(entries))
            text ("%d / %d" % (page+1, len(entries)))
            textbutton next_text action SetScreenVariable("page", (page+1) % len(entries))
        textbutton return_text action Return()

screen nani_full_image(path):
    modal True
    zorder 100
    add Solid("#000")
    add path xysize (config.screen_width, config.screen_height) fit "contain" align (0.5,0.5)
    key "dismiss" action Hide("nani_full_image")
    key "game_menu" action Hide("nani_full_image")

screen nani_archive_rows(rows, locked_text, images=False):
    vbox:
        spacing 20
        for entry_key, value in rows:
            if not nani_is_open(entry_key):
                text locked_text
            elif images:
                imagebutton idle Transform(value,xysize=(config.screen_width//3,config.screen_height//3)) action Show("nani_full_image",path=value)
            else:
                text value substitute False
