using System;
using System.Collections.Concurrent;
using System.Linq;
using System.Threading.Tasks;
using BepInEx;
#if BEPINEX6
using BepInEx.Unity.Mono;
#endif
using BepInEx.Logging;
using UnityEngine;

namespace N2R4A.QABridge
{
    [BepInPlugin("n2r4a.qabridge.mono", "N2R4A QA Bridge (Mono)", "0.1.0")]
    public class Plugin : BaseUnityPlugin
    {
        internal static ManualLogSource LogSrc;
        private static readonly ConcurrentQueue<Action> _queue = new ConcurrentQueue<Action>();
        private static readonly ConcurrentQueue<TaskCompletionSource<byte[]>> _shots = new ConcurrentQueue<TaskCompletionSource<byte[]>>();
        private QABridgeHttpServer _server;

        private void Awake()
        {
            LogSrc = Logger;
            Application.runInBackground = true;
            var portCfg = Config.Bind("Server", "Port", 19876, "Loopback HTTP port for N2R4A QA Bridge.");
            var titleCfg = Config.Bind("Scene", "TitleUiPatterns", "TitleUI,TitleBG,TitleScreen,TitleMenu,CustomTitle", "Comma-separated substrings for title UI objects to hide on /goto.");

            NaninovelBridge.LogWarning = msg => LogSrc?.LogWarning(msg);
            NaninovelBridge.TitlePatterns = titleCfg.Value
                .Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries)
                .Select(s => s.Trim())
                .ToArray();

            DontDestroyOnLoad(gameObject);
            gameObject.hideFlags = HideFlags.HideAndDontSave;

            _server = new QABridgeHttpServer(portCfg.Value, RunOnMainThread, CapturePngOnMainThread);
            _server.Start();
            Logger.LogInfo($"N2R4A QA Bridge (Mono) listening on http://127.0.0.1:{portCfg.Value}/");
        }

        private void OnDestroy()
        {
            _server?.Stop();
        }

        private void Update()
        {
            if (!Application.runInBackground) Application.runInBackground = true;
            while (_queue.TryDequeue(out var act))
            {
                try { act(); }
                catch (Exception ex) { LogSrc?.LogError(ex); }
            }
        }

        private void LateUpdate()
        {
            if (_shots.TryDequeue(out var tcs))
                StartCoroutine(CaptureAfterRender(tcs));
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

        private static object RunOnMainThread(Func<object> fn, int timeoutMs)
        {
            var tcs = new TaskCompletionSource<object>();
            _queue.Enqueue(() =>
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
            _shots.Enqueue(tcs);
            if (!tcs.Task.Wait(timeoutMs))
                throw new TimeoutException("Screenshot capture timed out.");
            return tcs.Task.Result;
        }
    }
}
