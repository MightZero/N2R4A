# Run only in the isolated test project. RENPY session survives rollback and load.
default n2_marker = 0
init python:
    import os as n2_os
    def n2_snapshot():
        return _qa_json.dumps(dict(marker=store.n2_marker, event=store.nani_last_event,
            state=n2r4a_export_live_state(), selection={k:sorted(v.get("layers") or []) for k,v in store.nani_actors.items()},
            flags={k:getattr(store,k) for k in n2_os.environ["N2_FLAGS"].split(",")}), sort_keys=True, ensure_ascii=True, default=str)

    def n2_check_state(stage):
        data = n2_snapshot()
        if data != renpy.session["n2_expected"]:
            print("N2_DIFF", data, renpy.session["n2_expected"], flush=True)
            raise Exception(stage + " did not restore state")
        print("N2_OK", stage, store.nani_last_event, len(store.nani_actors), len(store.nani_bubbles), flush=True)

    def _n2_on_load():
        n2_check_state("after_load_callback")
        print("N2_AFTER_LOAD", store.n2_marker, renpy.session.get("n2_step"), flush=True)
    config.after_load_callbacks.append(_n2_on_load)

    def n2_drive():
        phase = renpy.session.get("n2_step")
        print("N2_STEP", phase, store.n2_marker, flush=True)
        if phase == "before":
            renpy.session["n2_step"] = "initial"
            return True
        if phase == "initial":
            renpy.session["n2_expected"] = n2_snapshot()
            renpy.take_screenshot()
            renpy.save("n2-isolated", extra_info="roundtrip")
            assert renpy.can_load("n2-isolated")
            print("N2_OK save", renpy.slot_json("n2-isolated").get("_save_name"), flush=True)
            renpy.session["n2_step"] = "change"
            return True
        if phase == "change":
            assert store.n2_marker == 123 and not store.nani_actors
            renpy.session["n2_step"] = "rollback"
            renpy.rollback(checkpoints=1, greedy=False)
            raise Exception("rollback returned")
        if phase == "rollback":
            n2_check_state("rollback")
            renpy.session["n2_step"] = "load"
            return True
        if phase == "load":
            assert store.n2_marker == 123 and not store.nani_actors
            renpy.session["n2_step"] = "loaded"
            renpy.load("n2-isolated")
            raise Exception("load returned")
        if phase == "loaded":
            n2_check_state("load")
            renpy.session["n2_step"] = "done"
            renpy.quit()
        raise Exception("invalid step " + str(phase))

screen n2_drive_screen():
    timer 0.25 repeat True action Function(n2_drive, _update_screens=False)

label n2_roundtrip:
    $ renpy.session.setdefault("n2_step", "before")
    scene bg black
    $ n2r4a_replay_frame(n2_os.environ["N2_FRAME"])
    $ n2_marker = 41
    $ setattr(store, n2_os.environ["N2_FLAGS"].split(",")[0], 7)
    show screen n2_drive_screen
    narrator "Before"
    $ print("N2_AT_A", renpy.session.get("n2_step"), flush=True)
    show screen n2_drive_screen
    narrator "A"
    if renpy.session["n2_step"] == "done":
        hide screen n2_drive_screen
        return
    $ print("N2_ADVANCED",flush=True)
    $ n2_marker = 123
    $ setattr(store, n2_os.environ["N2_FLAGS"].split(",")[0], 22)
    $ nani_reset_state()
    show screen n2_drive_screen
    narrator "B"
    $ raise Exception("second dialogue returned")

testcase n2_check:
    run Jump("n2_roundtrip")
    pause 3
    $ assert renpy.session.get("n2_step") == "done"
