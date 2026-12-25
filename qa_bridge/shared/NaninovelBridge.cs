using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using UnityEngine;

namespace N2R4A.QABridge
{
    /// <summary>
    /// Reflection-based bridge into Elringus.Naninovel.Runtime supporting both IL2CPP and Mono builds.
    /// </summary>
    internal static class NaninovelBridge
    {
        public static Action<string> LogWarning = _ => { };
        public static string[] TitlePatterns = new[] { "TitleUI", "TitleBG", "TitleScreen", "TitleMenu", "CustomTitle" };

        private static Assembly _naniAsm;

        private static Assembly GetNaniAsm()
        {
            if (_naniAsm != null) return _naniAsm;
            _naniAsm = AppDomain.CurrentDomain.GetAssemblies()
                .FirstOrDefault(a => a.GetName().Name == "Elringus.Naninovel.Runtime");
            return _naniAsm;
        }

        private static Type NaniType(string fullName) => GetNaniAsm()?.GetType(fullName);

        private static bool IsInitialized()
        {
            var eng = NaniType("Naninovel.Engine");
            var prop = eng?.GetProperty("Initialized", BindingFlags.Public | BindingFlags.Static);
            return prop != null && (bool)(prop.GetValue(null, null) ?? false);
        }

        private static object GetService(string ifaceFullName)
        {
            var eng = NaniType("Naninovel.Engine");
            var iface = NaniType(ifaceFullName);
            if (eng == null || iface == null) return null;
            var mi = eng.GetMethods(BindingFlags.Public | BindingFlags.Static)
                .FirstOrDefault(m => m.Name == "GetService" && m.IsGenericMethodDefinition && m.GetParameters().Length == 0);
            if (mi == null) return null;
            return mi.MakeGenericMethod(iface).Invoke(null, null);
        }

        public static object GetHealth() => new
        {
            ok = true,
#if IL2CPP
            backend = "il2cpp",
#else
            backend = "mono",
#endif
            naninovelLoaded = GetNaniAsm() != null,
            initialized = IsInitialized(),
            screen = new[] { Screen.width, Screen.height },
            timeScale = Time.timeScale,
        };

        private static object CastRuntime(object obj, string naniTypeName)
        {
            if (obj == null) return null;
            var target = NaniType(naniTypeName);
            if (target == null) return null;
            if (target.IsInstanceOfType(obj)) return obj;
#if IL2CPP
            try
            {
                var tryCast = typeof(Il2CppInterop.Runtime.InteropTypes.Il2CppObjectBase)
                    .GetMethods(BindingFlags.Public | BindingFlags.Instance)
                    .FirstOrDefault(m => m.Name == "TryCast" && m.IsGenericMethodDefinition && m.GetParameters().Length == 0);
                if (tryCast == null) return null;
                return tryCast.MakeGenericMethod(target).Invoke(obj, null);
            }
            catch
            {
                return null;
            }
#else
            return null;
#endif
        }

        private static List<object> EnumerateAny(object col)
        {
            var items = new List<object>();
            if (col == null) return items;
            if (col is IEnumerable ie)
            {
                foreach (var x in ie) items.Add(x);
                return items;
            }
#if IL2CPP
            if (col is Il2CppInterop.Runtime.InteropTypes.Il2CppObjectBase il2Obj)
            {
                try
                {
                    var il2Enum = il2Obj.TryCast<Il2CppSystem.Collections.IEnumerable>();
                    if (il2Enum != null)
                    {
                        var en = il2Enum.GetEnumerator();
                        int guard = 0;
                        while (en != null && guard++ < 4096 && en.MoveNext())
                            items.Add(en.Current);
                        return items;
                    }
                }
                catch (Exception ex) { LogWarning("EnumerateAny Il2Cpp: " + ex.Message); }
            }
#endif
            try
            {
                var ct = col.GetType();
                var getEnum = ct.GetMethod("GetEnumerator", BindingFlags.Public | BindingFlags.Instance, null, Type.EmptyTypes, null)
                    ?? ct.GetInterfaces().Select(i => i.GetMethod("GetEnumerator", Type.EmptyTypes)).FirstOrDefault(m => m != null);
                var en = getEnum?.Invoke(col, null);
                if (en == null) return items;
                try
                {
                    var et = en.GetType();
                    var moveNext = et.GetMethod("MoveNext", Type.EmptyTypes)
                        ?? et.GetInterfaces().Select(i => i.GetMethod("MoveNext", Type.EmptyTypes)).FirstOrDefault(m => m != null);
                    var curProp = et.GetProperties(BindingFlags.Public | BindingFlags.Instance).FirstOrDefault(p => p.Name == "Current")
                        ?? et.GetInterfaces().SelectMany(i => i.GetProperties()).FirstOrDefault(p => p.Name == "Current");
                    if (moveNext == null || curProp == null) return items;
                    int guard = 0;
                    while (guard++ < 4096 && (bool)(moveNext.Invoke(en, null) ?? false))
                        items.Add(curProp.GetValue(en, null));
                }
                finally
                {
                    try { en.GetType().GetMethod("Dispose", Type.EmptyTypes)?.Invoke(en, null); } catch { }
                }
            }
            catch (Exception ex) { LogWarning("EnumerateAny: " + ex.Message); }
            return items;
        }

        private static object GetProp(object obj, string name)
        {
            if (obj == null) return null;
            try
            {
                var t = obj.GetType();
                var p = t.GetProperties(BindingFlags.Public | BindingFlags.Instance).FirstOrDefault(x => x.Name == name)
                    ?? t.GetInterfaces().SelectMany(i => i.GetProperties()).FirstOrDefault(x => x.Name == name);
                return p?.GetValue(obj, null);
            }
            catch { return null; }
        }

        private static void SetProp(object obj, string name, object value)
        {
            if (obj == null) return;
            var t = obj.GetType();
            var p = t.GetProperties(BindingFlags.Public | BindingFlags.Instance).FirstOrDefault(x => x.Name == name && x.CanWrite)
                ?? t.GetInterfaces().SelectMany(i => i.GetProperties()).FirstOrDefault(x => x.Name == name && x.CanWrite);
            p?.SetValue(obj, value, null);
        }

        private static List<object> GetManagerActors(object mgr)
        {
            if (mgr == null) return new List<object>();
            try
            {
                var actorMgr = CastRuntime(mgr, "Naninovel.IActorManager") ?? mgr;
                var getAll = actorMgr.GetType().GetMethods(BindingFlags.Public | BindingFlags.Instance)
                        .FirstOrDefault(m => m.Name == "GetAllActors" && m.GetParameters().Length == 0)
                    ?? mgr.GetType().GetMethods(BindingFlags.Public | BindingFlags.Instance)
                        .FirstOrDefault(m => m.Name == "GetAllActors" && m.GetParameters().Length == 0);
                if (getAll != null)
                {
                    var target = getAll.DeclaringType.IsInstanceOfType(actorMgr) ? actorMgr : mgr;
                    return EnumerateAny(getAll.Invoke(target, null));
                }
                return EnumerateAny(GetProp(actorMgr, "Actors") ?? GetProp(mgr, "Actors"));
            }
            catch (Exception ex)
            {
                LogWarning("GetManagerActors: " + ex.Message);
                return new List<object>();
            }
        }

        private static void ClearSceneForJump()
        {
            foreach (var iface in new[] { "Naninovel.IBackgroundManager", "Naninovel.ICharacterManager" })
            {
                try
                {
                    var mgr = GetService(iface);
                    if (mgr == null) continue;
                    var actorMgr = CastRuntime(mgr, "Naninovel.IActorManager") ?? mgr;
                    var remAll = actorMgr.GetType().GetMethod("RemoveAllActors", Type.EmptyTypes)
                        ?? mgr.GetType().GetMethod("RemoveAllActors", Type.EmptyTypes);
                    if (remAll != null)
                        remAll.Invoke(remAll.DeclaringType.IsInstanceOfType(actorMgr) ? actorMgr : mgr, null);
                    else
                        foreach (var actor in GetManagerActors(mgr))
                            SetProp(CastRuntime(actor, "Naninovel.IActor") ?? actor, "Visible", false);
                }
                catch (Exception ex) { LogWarning($"ClearSceneForJump {iface}: {ex.Message}"); }
            }

            try
            {
                var pMgr = GetService("Naninovel.ITextPrinterManager");
                if (pMgr != null)
                {
                    foreach (var actor in GetManagerActors(pMgr))
                    {
                        var ia = CastRuntime(actor, "Naninovel.IActor") ?? actor;
                        SetProp(ia, "Visible", false);
                        var tp = CastRuntime(actor, "Naninovel.ITextPrinterActor");
                        if (tp != null) SetProp(tp, "Text", "");
                    }
                }
            }
            catch (Exception ex) { LogWarning("ClearSceneForJump ITextPrinterManager: " + ex.Message); }

            try
            {
                var sMgr = GetService("Naninovel.ISpawnManager");
                sMgr?.GetType().GetMethod("DestroyAllSpawned", Type.EmptyTypes)?.Invoke(sMgr, null);
            }
            catch (Exception ex) { LogWarning("ClearSceneForJump ISpawnManager: " + ex.Message); }

            try
            {
                var camMgr = GetService("Naninovel.ICameraManager");
                if (camMgr != null)
                {
                    SetProp(camMgr, "Offset", Vector3.zero);
                    SetProp(camMgr, "Zoom", 0f);
                    SetProp(camMgr, "Rotation", Quaternion.identity);
                }
            }
            catch (Exception ex) { LogWarning("ClearSceneForJump ICameraManager: " + ex.Message); }
        }

        private static bool MatchesTitlePattern(string text)
        {
            if (string.IsNullOrEmpty(text)) return false;
            foreach (var pat in TitlePatterns ?? Array.Empty<string>())
            {
                if (!string.IsNullOrEmpty(pat) && text.IndexOf(pat, StringComparison.OrdinalIgnoreCase) >= 0)
                    return true;
            }
            return false;
        }

        private static void HideTitleUi()
        {
            try
            {
                var uiMgr = GetService("Naninovel.IUIManager");
                if (uiMgr != null)
                {
                    var getAll = uiMgr.GetType().GetMethod("GetManagedUIs", Type.EmptyTypes);
                    foreach (var ui in EnumerateAny(getAll?.Invoke(uiMgr, null)))
                    {
                        if (ui == null) continue;
                        var ut = ui.GetType();
                        var goObj = GetProp(ui, "gameObject") as GameObject;
                        if (MatchesTitlePattern(ut.Name) || MatchesTitlePattern(goObj?.name))
                        {
                            var setVis = ut.GetMethod("SetVisibility");
                            if (setVis != null)
                            {
                                var ps = setVis.GetParameters();
                                var args = new object[ps.Length];
                                args[0] = false;
                                for (int i = 1; i < ps.Length; i++)
                                    args[i] = ps[i].HasDefaultValue ? ps[i].DefaultValue : 0f;
                                setVis.Invoke(ui, args);
                            }
                            ut.GetMethod("Hide", Type.EmptyTypes)?.Invoke(ui, null);
                            if (goObj != null) goObj.SetActive(false);
                        }
                    }
                }
            }
            catch (Exception ex) { LogWarning("HideTitleUi IUIManager: " + ex.Message); }

            try
            {
                var gos = UnityEngine.Object.FindObjectsOfType<GameObject>();
                if (gos != null)
                {
                    foreach (var go in gos)
                    {
                        if (go != null && go.activeInHierarchy && MatchesTitlePattern(go.name))
                            go.SetActive(false);
                    }
                }
            }
            catch (Exception ex) { LogWarning("HideTitleUi FindObjects: " + ex.Message); }
        }

        public static object DumpUis()
        {
            var res = new List<object>();
            var uiMgr = GetService("Naninovel.IUIManager");
            if (uiMgr == null) return new { ok = false, error = "IUIManager missing" };
            var getAll = uiMgr.GetType().GetMethod("GetManagedUIs", Type.EmptyTypes);
            foreach (var ui in EnumerateAny(getAll?.Invoke(uiMgr, null)))
            {
                if (ui == null) continue;
                var ut = ui.GetType();
                var goObj = GetProp(ui, "gameObject") as GameObject;
                var vis = GetProp(ui, "Visible");
                res.Add(new { type = ut.Name, go = goObj?.name, active = goObj?.activeInHierarchy, visible = vis });
            }
            return new { ok = true, uis = res };
        }

        public static object DumpVars()
        {
            var dict = new Dictionary<string, object>();
            var varMgr = GetService("Naninovel.ICustomVariableManager");
            if (varMgr == null) return new { ok = false, error = "ICustomVariableManager missing" };
            try
            {
                var getAll = varMgr.GetType().GetMethod("GetAllVariables", Type.EmptyTypes);
                foreach (var v in EnumerateAny(getAll?.Invoke(varMgr, null)))
                {
                    var name = GetProp(v, "Name")?.ToString();
                    var val = GetProp(v, "Value");
                    if (!string.IsNullOrEmpty(name))
                        dict[name] = val;
                }
            }
            catch (Exception ex) { return new { ok = false, error = ex.Message }; }
            return new { ok = true, variables = dict };
        }

        public static object RunScriptText(string code)
        {
            if (!IsInitialized()) return new { ok = false, error = "Engine not initialized" };
            var player = GetService("Naninovel.IScriptPlayer");
            if (player == null) return new { ok = false, error = "IScriptPlayer missing" };

            try { player.GetType().GetMethod("Stop", Type.EmptyTypes)?.Invoke(player, null); } catch { }
            Time.timeScale = 1f;
            HideTitleUi();

            var scriptType = NaniType("Naninovel.Script");
            var fromText = scriptType?.GetMethods(BindingFlags.Public | BindingFlags.Static)
                .FirstOrDefault(m => m.Name == "FromScriptText" && m.GetParameters().Length >= 2);
            if (fromText == null) return new { ok = false, error = "Script.FromScriptText not found" };

            var ps = fromText.GetParameters();
            var fArgs = new object[ps.Length];
            fArgs[0] = "N2R4A_QA_Replay";
            fArgs[1] = code;
            for (int i = 2; i < ps.Length; i++)
                fArgs[i] = ps[i].HasDefaultValue ? ps[i].DefaultValue : null;

            var scriptObj = fromText.Invoke(null, fArgs);
            if (scriptObj == null) return new { ok = false, error = "FromScriptText returned null" };

            var playMi = player.GetType().GetMethods(BindingFlags.Public | BindingFlags.Instance)
                .FirstOrDefault(m => (m.Name == "PreloadAndPlayAsync" || m.Name == "Play")
                    && m.GetParameters().Length >= 2
                    && m.GetParameters()[0].ParameterType == scriptType);
            if (playMi == null) return new { ok = false, error = "Play/PreloadAndPlayAsync(Script, int) not found" };

            var pps = playMi.GetParameters();
            var pArgs = new object[pps.Length];
            pArgs[0] = scriptObj;
            pArgs[1] = 0;
            for (int i = 2; i < pps.Length; i++)
                pArgs[i] = pps[i].HasDefaultValue ? pps[i].DefaultValue : 0;

            playMi.Invoke(player, pArgs);
            return new { ok = true, lines = code.Split('\n').Length, via = playMi.Name };
        }

        public static object Goto(string scriptName, int lineIndex)
        {
            if (!IsInitialized()) return new { ok = false, error = "Engine not initialized" };
            var player = GetService("Naninovel.IScriptPlayer");
            if (player == null) return new { ok = false, error = "IScriptPlayer missing" };

            try { player.GetType().GetMethod("Stop", Type.EmptyTypes)?.Invoke(player, null); } catch { }
            Time.timeScale = 1f;
            HideTitleUi();
            ClearSceneForJump();

            var strMi = player.GetType().GetMethods(BindingFlags.Public | BindingFlags.Instance)
                .FirstOrDefault(m => m.Name == "PreloadAndPlayAsync"
                    && m.GetParameters().Length >= 2
                    && m.GetParameters()[0].ParameterType == typeof(string));
            if (strMi != null)
            {
                var pars = strMi.GetParameters();
                var args = new object[pars.Length];
                args[0] = scriptName;
                args[1] = lineIndex;
                for (int i = 2; i < pars.Length; i++)
                    args[i] = pars[i].HasDefaultValue ? pars[i].DefaultValue : 0;
                strMi.Invoke(player, args);
                return new { ok = true, script = scriptName, line = lineIndex, via = "instance_string" };
            }

            var extType = NaniType("Naninovel.ScriptPlayerExtensions");
            var extMi = extType?.GetMethods(BindingFlags.Public | BindingFlags.Static)
                .FirstOrDefault(m => m.Name == "PreloadAndPlayAsync"
                    && m.GetParameters().Length >= 2
                    && m.GetParameters()[1].ParameterType == typeof(string));
            if (extMi != null)
            {
                var pars = extMi.GetParameters();
                var args = new object[pars.Length];
                args[0] = player;
                args[1] = scriptName;
                if (pars.Length >= 3) args[2] = lineIndex;
                for (int i = 3; i < pars.Length; i++)
                    args[i] = pars[i].HasDefaultValue ? pars[i].DefaultValue : (pars[i].ParameterType.IsValueType ? Activator.CreateInstance(pars[i].ParameterType) : null);
                extMi.Invoke(null, args);
                return new { ok = true, script = scriptName, line = lineIndex, via = "ext_string" };
            }

            return new { ok = false, error = "No string PreloadAndPlayAsync overload found" };
        }

        public static object Control(string action)
        {
            if (!IsInitialized()) return new { ok = false, error = "Engine not initialized" };
            var player = GetService("Naninovel.IScriptPlayer");
            if (player == null) return new { ok = false, error = "IScriptPlayer missing" };

            switch (action)
            {
                case "pause":
                    player.GetType().GetMethod("Stop", Type.EmptyTypes)?.Invoke(player, null);
                    Time.timeScale = 0f;
                    return new { ok = true, action, timeScale = Time.timeScale };
                case "resume":
                    Time.timeScale = 1f;
                    player.GetType().GetMethod("Resume", Type.EmptyTypes)?.Invoke(player, null);
                    return new { ok = true, action, timeScale = Time.timeScale };
                case "step":
                    Time.timeScale = 1f;
                    player.GetType().GetMethod("PlayNextAsync")?.Invoke(player, null);
                    return new { ok = true, action };
                case "continue":
                {
                    var setWait = player.GetType().GetMethod("SetWaitingForInputEnabled");
                    if (setWait != null) setWait.Invoke(player, new object[] { false });
                    else player.GetType().GetMethod("Resume", Type.EmptyTypes)?.Invoke(player, null);
                    return new { ok = true, action, timeScale = Time.timeScale };
                }
                case "fast_on":
                    Time.timeScale = 15f;
                    return new { ok = true, action, timeScale = Time.timeScale };
                case "fast_off":
                    Time.timeScale = 1f;
                    return new { ok = true, action, timeScale = Time.timeScale };
                default:
                    return new { ok = false, error = "unknown action: " + action };
            }
        }

        private static int ClampByte(int v) => v < 0 ? 0 : (v > 255 ? 255 : v);

        private static string ColorToHex(Color c)
        {
            int r = ClampByte((int)Math.Round(c.r * 255f));
            int g = ClampByte((int)Math.Round(c.g * 255f));
            int b = ClampByte((int)Math.Round(c.b * 255f));
            int a = ClampByte((int)Math.Round(c.a * 255f));
            return $"#{r:X2}{g:X2}{b:X2}{a:X2}";
        }

        private static float[] Vec3(Vector3 v) => new[] { (float)Math.Round(v.x, 4), (float)Math.Round(v.y, 4), (float)Math.Round(v.z, 4) };

        private static object DumpActors(string serviceIface)
        {
            var mgr = GetService(serviceIface);
            if (mgr == null) return Array.Empty<object>();
            var list = new List<object>();

            foreach (var rawActor in GetManagerActors(mgr))
            {
                if (rawActor == null) continue;
                try
                {
                    var actor = CastRuntime(rawActor, "Naninovel.IActor") ?? rawActor;
                    var id = GetProp(actor, "Id")?.ToString() ?? GetProp(rawActor, "Id")?.ToString() ?? "";
                    var visObj = GetProp(actor, "Visible") ?? GetProp(rawActor, "Visible");
                    if (visObj is bool vb && !vb) continue;
                    var app = GetProp(actor, "Appearance")?.ToString() ?? GetProp(rawActor, "Appearance")?.ToString() ?? "";
                    var posObj = GetProp(actor, "Position") ?? GetProp(rawActor, "Position");
                    var scaleObj = GetProp(actor, "Scale") ?? GetProp(rawActor, "Scale");
                    var tintObj = GetProp(actor, "TintColor") ?? GetProp(rawActor, "TintColor");
                    var charActor = CastRuntime(rawActor, "Naninovel.ICharacterActor");
                    var lookObj = (charActor != null ? GetProp(charActor, "LookDirection") : null)?.ToString() ?? "";

                    list.Add(new
                    {
                        id,
                        visible = true,
                        appearance = app,
                        position = posObj is Vector3 pv ? Vec3(pv) : null,
                        scale = scaleObj is Vector3 sv ? Vec3(sv) : null,
                        tint = tintObj is Color cv ? ColorToHex(cv) : null,
                        look = lookObj,
                    });
                }
                catch (Exception ex) { LogWarning($"DumpActors({serviceIface}): {ex.Message}"); }
            }
            return list;
        }

        public static object GetState()
        {
            if (!IsInitialized()) return new { ok = false, error = "Engine not initialized" };

            object camInfo = null;
            var camMgr = GetService("Naninovel.ICameraManager");
            if (camMgr != null)
            {
                var off = GetProp(camMgr, "Offset");
                var zoom = GetProp(camMgr, "Zoom");
                var camObj = GetProp(camMgr, "Camera") as Camera;
                camInfo = new
                {
                    offset = off is Vector3 ov ? Vec3(ov) : null,
                    zoom,
                    orthoSize = camObj != null ? (float?)Math.Round(camObj.orthographicSize, 4) : null,
                };
            }

            object playInfo = null;
            var player = GetService("Naninovel.IScriptPlayer");
            if (player != null)
            {
                var curScript = GetProp(player, "PlayedScript");
                var cmd = GetProp(player, "PlayedCommand");
                var spot = GetProp(cmd, "PlaybackSpot");
                playInfo = new
                {
                    script = GetProp(curScript, "Name")?.ToString(),
                    index = GetProp(player, "PlayedIndex"),
                    lineIndex = GetProp(spot, "LineIndex"),
                    playing = GetProp(player, "Playing"),
                    waitingForInput = GetProp(player, "WaitingForInput"),
                };
            }

            return new
            {
                ok = true,
                screen = new[] { Screen.width, Screen.height },
                player = playInfo,
                camera = camInfo,
                backgrounds = DumpActors("Naninovel.IBackgroundManager"),
                characters = DumpActors("Naninovel.ICharacterManager"),
            };
        }
    }
}
