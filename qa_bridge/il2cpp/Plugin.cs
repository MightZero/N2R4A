using BepInEx.Unity.IL2CPP.Utils.Collections;
using System;
using System.Collections.Concurrent;
using System.Linq;
using System.Threading.Tasks;
using BepInEx;
using BepInEx.Configuration;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using Il2CppInterop.Runtime.Injection;
using UnityEngine;

namespace N2R4A.QABridge
{
    [BepInPlugin("n2r4a.qabridge.il2cpp", "N2R4A QA Bridge (IL2CPP)", "0.1.0")]
    public class Plugin : BasePlugin
    {
        internal static ManualLogSource LogSrc;
        private static QABridgeHttpServer _server;

        public override void Load()
        {
            LogSrc = Log;
            var portCfg = Config.Bind("Server", "Port", 19876, "Loopback HTTP port for N2R4A QA Bridge.");
            var titleCfg = Config.Bind("Scene", "TitleUiPatterns", "TitleUI,TitleBG,TitleScreen,TitleMenu,CustomTitle", "Comma-separated substrings for title UI objects to hide on /goto.");

            NaninovelBridge.LogWarning = msg => LogSrc?.LogWarning(msg);
            NaninovelBridge.TitlePatterns = titleCfg.Value
                .Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries)
                .Select(s => s.Trim())
                .ToArray();

            ClassInjector.RegisterTypeInIl2Cpp<QARunner>();
            var go = new GameObject("N2R4A_QABridge_Runner");
            UnityEngine.Object.DontDestroyOnLoad(go);
            go.hideFlags = HideFlags.HideAndDontSave;
            go.AddComponent<QARunner>();

            _server = new QABridgeHttpServer(portCfg.Value, RunOnMainThread, CapturePngOnMainThread);
            _server.Start();
            Log.LogInfo($"N2R4A QA Bridge (IL2CPP) listening on http://127.0.0.1:{portCfg.Value}/");
        }

        private static object RunOnMainThread(Func<object> fn, int timeoutMs)
        {
            var tcs = new TaskCompletionSource<object>();
            QARunner.Enqueue(() =>
            {
                try { tcs.SetResult(fn()); }
                catch (Exception ex) { tcs.SetException(ex); }
            });
            if (!tcs.Task.Wait(timeoutMs))
                throw new TimeoutException("Main-thread command timed out.");
            return tcs.Task.Result;
        }

        private static byte[] CapturePngOnMainThread(int timeoutMs)
        {
            var tcs = new TaskCompletionSource<byte[]>();
            QARunner.EnqueueShot(tcs);
            if (!tcs.Task.Wait(timeoutMs))
                throw new TimeoutException("Screenshot capture timed out.");
            return tcs.Task.Result;
        }
    }

    public class QARunner : MonoBehaviour
    {
        private static readonly ConcurrentQueue<Action> _queue = new();
        private static readonly ConcurrentQueue<TaskCompletionSource<byte[]>> _shots = new();

        public QARunner(IntPtr ptr) : base(ptr) { }

        public static void Enqueue(Action a) => _queue.Enqueue(a);
        public static void EnqueueShot(TaskCompletionSource<byte[]> tcs) => _shots.Enqueue(tcs);

        private void Update()
        {
            while (_queue.TryDequeue(out var act))
            {
                try { act(); }
                catch (Exception ex) { Plugin.LogSrc?.LogError(ex); }
            }
        }

        private void LateUpdate()
        {
            if (_shots.TryDequeue(out var tcs))
                StartCoroutine(CaptureAfterRender(tcs).WrapToIl2Cpp());
        }

        private static System.Collections.IEnumerator CaptureAfterRender(TaskCompletionSource<byte[]> tcs)
        {
            // LateUpdate precedes camera rendering. Read only the final composited frame.
            yield return new WaitForEndOfFrame();
            var previous = RenderTexture.active;
            Texture2D texture = null;
            try
            {
                RenderTexture.active = null;
                texture = ScreenCapture.CaptureScreenshotAsTexture();
                if (texture == null) throw new InvalidOperationException("No rendered frame");
                if (!FrameCapture.HasPixels(texture))
                    FrameCapture.RenderCameras(texture);
                tcs.TrySetResult(ImageConversion.EncodeToPNG(texture));
            }
            catch (Exception ex) { tcs.TrySetException(ex); }
            finally
            {
                if (texture != null) UnityEngine.Object.Destroy(texture);
                RenderTexture.active = previous;
            }
        }
    }
}
