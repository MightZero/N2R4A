## Example game-specific adapter template for N2R4A.
## Copy this folder outside the repository (or to a gitignored path) and customize
## it for the specific game you are authorized to port.

init 1 python:
    # Register custom Unity UI prefabs:
    # def _handle_example_ui(params, ev_id, line):
    #     return True
    # nani_register_ui_handler("ExampleCustomUI", _handle_example_ui)

    # Register custom Naninovel commands:
    # def _handle_example_cmd(params, ev_id, line):
    #     return True
    # nani_register_custom_cmd("ExampleCustomCommand", _handle_example_cmd)
    pass

# Optional custom dialogue screen:
# screen nani_custom_dialogue(who, what):
#     ...

# Optional extra main menu entries:
# screen nani_extra_menu():
#     textbutton "Gallery" action ShowMenu("gallery")
