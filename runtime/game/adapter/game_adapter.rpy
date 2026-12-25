## N2R4A Game-Specific Adapter Layer
##
## Put ALL game-specific UI handlers, custom Naninovel commands, and route/achievement
## hooks in this file so `game/engine/nani_*.rpy` stays 100% generic and upgradeable.

init 1 python:
    # Example: register a game-specific interactive UI prefab from Unity:
    #
    # def _handle_my_custom_ui(params, ev_id, line):
    #     if hasattr(store, "hide_printer"):
    #         store.hide_printer()
    #     result = renpy.call_screen("my_custom_ui_screen")
    #     ...
    #
    # nani_register_ui_handler("MyCustomUI", _handle_my_custom_ui)
    #
    # Example: register a game-specific Naninovel command:
    #
    # nani_register_custom_cmd("MyCustomCommand", lambda params, ev_id, line: True)
    pass
