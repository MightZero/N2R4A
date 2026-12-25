"""Schema and bounded values for the legacy managed-reference layout."""
import struct


class ActorRecord:
    def __init__(self, data, offset):
        self.data = data
        self.offset = offset

    def read(self, fmt):
        result, = struct.unpack_from("<" + fmt, self.data, self.offset)
        self.offset += struct.calcsize("<" + fmt)
        return result

    def text(self):
        size = self.read("I")
        if size > 16384:
            raise ValueError(f"Unexpected string length near {self.offset:#x}")
        start = self.offset
        self.offset += (size + 3) & ~3
        if self.offset > len(self.data):
            raise ValueError("Truncated string")
        return self.data[start:start + size].decode("utf-8")

    def boolean(self):
        value = self.read("I")
        if value not in (0, 1):
            raise ValueError(f"Unexpected boolean near {self.offset:#x}")
        return bool(value)

    def playback(self):
        return self.text(), self.read("i"), self.read("i")

    def dynamic(self):
        self.playback()
        expression = self.text()
        count = self.read("I")
        if count > 64:
            raise ValueError(f"Unexpected expression count near {self.offset:#x}")
        parts = [self.text() for _ in range(count)]
        return (expression, parts) if expression or parts else None

    def scalar(self, kind):
        if kind == "String":
            return self.text()
        if kind == "Integer":
            return self.read("i")
        if kind == "Boolean":
            return self.boolean()
        if kind == "Decimal":
            return self.read("f")
        if kind.startswith("Named"):
            name = self.optional("String")
            return {"name": name, "value": self.optional(kind[5:])}
        if kind.endswith("List"):
            count = self.read("I")
            if count > 4096:
                raise ValueError(f"Bad list size {count}")
            return [self.optional(kind[:-4]) for _ in range(count)]
        raise ValueError(f"Unsupported field type {kind}")

    def optional(self, kind):
        value = self.scalar(kind)
        return value if self.boolean() else None

    def parameter(self, kind):
        value = self.optional(kind)
        dynamic = self.dynamic()
        if dynamic:
            expr, parts = dynamic
            return {"expr":expr, "parts":parts}
        return value


# Managed field order of the legacy Elringus command set. Layout changes must
# be validated against record boundaries before accepting a new version.
FIELDS = {
    "AnimateActor": "ActorIds:StringList Loop:Boolean Appearance:String Transition:String Visibility:String ScenePositionX:String ScenePositionY:String PositionZ:String Rotation:String Scale:String TintColor:String EasingTypeName:String Duration:String",
    "ArrangeCharacters": "CharacterPositions:NamedDecimalList LookAtOrigin:Boolean Duration:Decimal",
    "HideActors": "ActorIds:StringList Duration:Decimal Remove:Boolean",
    "HideAllActors": "Duration:Decimal Remove:Boolean",
    "HideAllCharacters": "Duration:Decimal Remove:Boolean",
    "ModifyBackground": "Id:String Appearance:String Pose:String Transition:String TransitionParams:DecimalList DissolveTexturePath:String Visible:Boolean Position:DecimalList Rotation:DecimalList Scale:DecimalList TintColor:String EasingTypeName:String Duration:Decimal ScenePosition:DecimalList AppearanceAndTransition:NamedString",
    "ModifyCharacter": "Id:String Appearance:String Pose:String Transition:String TransitionParams:DecimalList DissolveTexturePath:String Visible:Boolean Position:DecimalList Rotation:DecimalList Scale:DecimalList TintColor:String EasingTypeName:String Duration:Decimal ScenePosition:DecimalList IdAndAppearance:NamedString LookDirection:String AvatarTexturePath:String",
    "ShowActors": "ActorIds:StringList Duration:Decimal",
    "SlideActor": "IdAndAppearance:NamedString FromPosition:DecimalList ToPosition:DecimalList Visible:Boolean EasingTypeName:String Duration:Decimal",
    "PlayBgm": "BgmPath:String IntroBgmPath:String Volume:Decimal Loop:Boolean FadeInDuration:Decimal GroupPath:String Duration:Decimal",
    "PlaySfx": "SfxPath:String Volume:Decimal Loop:Boolean FadeInDuration:Decimal GroupPath:String Duration:Decimal",
    "PlaySfxFast": "SfxPath:String Volume:Decimal Restart:Boolean Additive:Boolean GroupPath:String",
    "PlayVoice": "VoicePath:String Volume:Decimal GroupPath:String AuthorId:String",
    "StopBgm": "BgmPath:String FadeOutDuration:Decimal",
    "StopSfx": "SfxPath:String FadeOutDuration:Decimal",
    "StopVoice": "",
    "AutoSave": "",
    "CameraLook": "Enable:Boolean LookZone:DecimalList LookSpeed:DecimalList Gravity:Boolean",
    "AddChoice": "ChoiceSummary:String ButtonPath:String ButtonPosition:DecimalList HandlerId:String GotoPath:NamedString GosubPath:NamedString SetExpression:String OnSelected:StringList AutoPlay:Boolean ShowHandler:Boolean Duration:Decimal",
    "ClearChoiceHandler": "HandlerId:String Hide:Boolean",
    "ClearBacklog": "",
    "ExitToTitle": "",
    "FinishSceneTransition": "Transition:String TransitionParams:DecimalList DissolveTexturePath:String EasingTypeName:String Duration:Decimal",
    "HideUI": "UINames:StringList AllowToggle:Boolean Duration:Decimal",
    "InputCustomVariable": "VariableName:String Summary:String PredefinedValue:String PlayOnSubmit:Boolean",
    "LipSync": "CharIdAndAllow:NamedBoolean",
    "LoadScene": "SceneName:String Additive:Boolean",
    "Lock": "Id:String",
    "ModifyCamera": "Offset:DecimalList Roll:Decimal Rotation:DecimalList Zoom:Decimal Orthographic:Boolean ToggleTypeNames:StringList SetTypeNames:NamedBooleanList EasingTypeName:String Duration:Decimal",
    "OpenURL": "URL:String Target:String",
    "BeginIf": "Expression:String",
    "Else": "",
    "ElseIf": "Expression:String",
    "EndIf": "",
    "Gosub": "Path:NamedString ResetState:StringList",
    "Goto": "Path:NamedString ResetState:StringList",
    "Return": "ResetState:StringList",
    "Skip": "Enable:Boolean",
    "Stop": "",
    "Wait": "WaitMode:String OnFinished:StringList",
    "WaitForInput": "",
    "PlayMovie": "MovieName:String Duration:Decimal",
    "AppendLineBreak": "Count:Integer PrinterId:String AuthorId:String",
    "AppendText": "Text:String PrinterId:String AuthorId:String",
    "HidePrinter": "PrinterId:String Duration:Decimal",
    "ModifyTextPrinter": "Id:String Appearance:String Pose:String Transition:String TransitionParams:DecimalList DissolveTexturePath:String Visible:Boolean Position:DecimalList Rotation:DecimalList Scale:DecimalList TintColor:String EasingTypeName:String Duration:Decimal ScenePosition:DecimalList IdAndAppearance:NamedString MakeDefault:Boolean HideOther:Boolean",
    "PrintText": "Text:String PrinterId:String AuthorId:String RevealSpeed:Decimal ResetPrinter:Boolean DefaultPrinter:Boolean WaitForInput:Boolean LineBreaks:Integer ChangeVisibilityDuration:Decimal AutoVoiceId:String",
    "ResetText": "PrinterId:String",
    "SetTextStyle": "TextStyles:StringList PrinterId:String",
    "ShowPrinter": "PrinterId:String Duration:Decimal",
    "SkipInput": "",
    "ProcessInput": "InputEnabled:Boolean SetEnabled:NamedBooleanList",
    "PurgeRollback": "",
    "ResetState": "Exclude:StringList Only:StringList",
    "SetCustomVariable": "Expression:String",
    "ShowToastUI": "Text:String Appearance:String Duration:Decimal",
    "ShowUI": "UINames:StringList Duration:Decimal",
    "DestroyAllSpawned": "",
    "DestroySpawned": "Path:String Params:StringList",
    "Spawn": "Path:String Params:StringList ScenePosition:DecimalList Position:DecimalList Rotation:DecimalList Scale:DecimalList",
    "StartSceneTransition": "",
    "UnloadScene": "SceneName:String",
    "Unlock": "Id:String"
}


def decode_record(data, offset, script, cls, fields=None):
    reader = ActorRecord(data, offset)
    result = {}
    for key, kind in (("Wait", "Boolean"), ("ConditionalExpression", "String")):
        value = reader.parameter(kind)
        if value is not None:
            result[key] = value
    name, line, _ = reader.playback()
    if name != script:
        raise ValueError(f"Unexpected playback spot {name!r} for {script}")
    for field in (fields if fields is not None else FIELDS[cls]).split():
        key, kind = field.split(":")
        try:
            value = reader.parameter(kind)
        except (ValueError,struct.error) as exc:
            raise ValueError(f"{script}:{line} {cls}.{key} at {reader.offset}: {exc}") from exc
        if value is not None:
            result[key] = value
    return line, result, reader.offset


def decode_character(data, offset, chapter):
    reader = ActorRecord(data, offset)
    if (reader.text(), reader.text(), reader.text()) != ("ModifyCharacter", "Naninovel.Commands", "Elringus.Naninovel.Runtime"):
        raise ValueError("Invalid character header")
    return decode_record(data, reader.offset, chapter, "ModifyCharacter")[:2]
