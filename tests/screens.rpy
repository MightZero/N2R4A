init python:
    import os as _n2_os
    def n2_screen_snap(i):
        path = _n2_os.path.join(config.basedir, "screen_%02d.png" % i)
        with open(path, "wb") as f:
            f.write(renpy.screenshot_to_bytes((1280,720)))
        print("N2_FRAME", i, _qa_json.dumps(n2r4a_export_live_state(), default=str), flush=True)

label n2_screens:
    $ n2r4a_replaying = True
    $ n2_cases = _qa_json.loads(_n2_os.environ["N2_SCREENS"])
    $ n2_i = 0
    while n2_i < len(n2_cases):
        scene bg black
        $ n2_name, n2_args = n2_cases[n2_i]
        if n2_name == "event":
            $ n2r4a_replay_frame(*n2_args)
        else:
            $ renpy.show_screen(n2_name, *n2_args)
        $ renpy.pause(1.4,hard=True)
        $ n2_screen_snap(n2_i)
        $ renpy.hide_screen("say" if n2_name == "event" else n2_name)
        $ n2_i += 1
    $ print("N2_DONE screens", n2_i, flush=True)
    $ renpy.quit()

testcase n2_check:
    run Jump("n2_screens")
    pause 60
