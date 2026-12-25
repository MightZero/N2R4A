default current_printer = ""
default say_slot = "narr"
image bg black = Solid("#000")
image bg white = Solid("#fff")

screen say(who, what):
    if say_slot == "nani_bubble" and nani_bubbles:
        text what id "what" at Transform(alpha=0.0)
    elif renpy.has_screen("nani_custom_dialogue"):
        use expression "nani_custom_dialogue" pass (who, what)
    else:
        window:
            id "window"
            background Solid("#101521da")
            yalign 1.0
            xfill True
            padding (64, 32)
            vbox:
                spacing 12
                if who:
                    text who id "who" color "#96d5ff"
                text what id "what"

screen choice(items):
    modal True
    vbox:
        align (0.5, 0.5)
        spacing 12
        for item in items:
            textbutton item.caption:
                action item.action
                xalign 0.5
                padding (32, 12)
                background Solid("#101521ee")
                hover_background Solid("#245879")
                text_color "#ffffff"

screen bubble_layer():
    ## Same zorder as say/choice so menus render above fading bubbles.
    zorder 0

    $ nani_entries = []
    for npid, nent in (nani_bubbles or {}).items():
        $ ng = nani_compute_bubble_geom(npid, nent)
        if ng:
            $ nani_entries.append((ng, nani_bubble_alpha(nent)))
    for nfe in (nani_bubbles_fading or ()):
        $ nfa = nani_fading_alpha(nfe)
        if nfa > 0.0 and nfe.get("geom"):
            $ nani_entries.append((nfe["geom"], nfa))

    for geom, nba in nani_entries:
        $ ng = geom
        if ng["flip_x"]:
            add Transform(Transform(ng["file"], xysize=(ng["w"], ng["h"])), xzoom=-1.0, alpha=nba) xpos ng["x"] ypos ng["y"]
        else:
            add Transform(ng["file"], xysize=(ng["w"], ng["h"]), alpha=nba) xpos ng["x"] ypos ng["y"]
        text ng["text"]:
            size ng["fs"]
            bold ng["bold"]
            color ng["color"]
            outlines []
            line_spacing 3
            xpos ng["tx"]
            xanchor ng["xanc"]
            ypos ng["ty"]
            yanchor 0.5
            xmaximum ng["tw"]
            text_align ng["talign"]
            at Transform(alpha=nba)

    if nani_bubbles_animating():
        timer 0.03 repeat True action Function(nani_bubbles_tick)

screen main_menu():
    tag menu
    if renpy.has_screen("nani_title"):
        use expression "nani_title"
    else:
        add Solid("#101521")
        vbox:
            align (0.5, 0.5)
            spacing 22
            textbutton _("Start") action Start()
            textbutton _("Load") action ShowMenu("load")
            if renpy.has_screen("nani_extra_menu"):
                use expression "nani_extra_menu"
            textbutton _("Quit") action Quit(confirm=False)

init python:
    def nani_start_chapter(target):
        return [SetDict(renpy.session, "n2_chapter_target", target), Start("nani_chapter_start")]

label nani_chapter_start:
    scene bg black
    $ nani_reset_state()
    jump expression renpy.session.pop("n2_chapter_target", "start")

screen nani_chapters(entries):
    tag menu
    add Solid("#101521")
    vbox:
        align (0.5, 0.5)
        spacing 10
        for caption, target, unlocked in entries:
            textbutton caption action nani_start_chapter(target) sensitive unlocked text_insensitive_color "#637080"
        textbutton _("Return") action Return()

screen save():
    tag menu
    use nani_files(True)

screen load():
    tag menu
    use nani_files(False)

screen nani_files(saving):
    add Solid("#101521")
    vbox:
        align (0.5, 0.5)
        spacing 24
        grid 3 2:
            spacing 20
            for i in range(1, 7):
                button:
                    action (FileSave(i, confirm=False) if saving else FileLoad(i, confirm=False))
                    vbox:
                        add FileScreenshot(i)
                        text FileTime(i, empty=_("Empty Slot"))
        hbox:
            spacing 24
            textbutton _("Previous") action FilePagePrevious()
            textbutton _("Next") action FilePageNext()
            textbutton _("Return") action Return()

default n2r4a_replaying = False
screen nani_controls():
    if not main_menu and not n2r4a_replaying and not getattr(store, "nani_embedded_controls", False):
        hbox:
            align (0.98, 0.02)
            spacing 14
            textbutton _("Back") action Rollback()
            textbutton _("Save") action ShowMenu("save")
            textbutton _("Load") action ShowMenu("load")

init python:
    config.overlay_screens.append("nani_controls")

# Standalone templates have no host gui.init() to install the menu labels.
init 990 python:
    if not renpy.has_label("main_menu") and not renpy.has_label("main_menu_screen"):
        layout.screen_main_menu()
