using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace N2R4A.QABridge
{
    /// <summary>
    /// Lightweight loopback TCP/HTTP server shared by IL2CPP and Mono QA Bridge plugins.
    /// Avoids System.Net.HttpListener issues inside Unity IL2CPP hosts on Windows.
    /// </summary>
    internal sealed class QABridgeHttpServer
    {
        private readonly int _port;
        private readonly Func<Func<object>, int, object> _runMain;
        private readonly Func<int, byte[]> _captureShot;
        private TcpListener _listener;
        private Thread _thread;
        private volatile bool _running;

        public QABridgeHttpServer(
            int port,
            Func<Func<object>, int, object> runOnMainThread,
            Func<int, byte[]> captureShotOnMainThread)
        {
            _port = port;
            _runMain = runOnMainThread;
            _captureShot = captureShotOnMainThread;
        }

        public void Start()
        {
            _running = true;
            _listener = new TcpListener(IPAddress.Loopback, _port);
            _listener.Start();
            _thread = new Thread(AcceptLoop) { IsBackground = true, Name = "N2R4A_QABridge_HTTP" };
            _thread.Start();
        }

        public void Stop()
        {
            _running = false;
            try { _listener?.Stop(); } catch { }
        }

        private void AcceptLoop()
        {
            while (_running)
            {
                TcpClient client;
                try { client = _listener.AcceptTcpClient(); }
                catch
                {
                    if (!_running) break;
                    continue;
                }
                ThreadPool.QueueUserWorkItem(_ => HandleClient(client));
            }
        }

        private static Dictionary<string, string> ParseQuery(string rawQuery)
        {
            var dict = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            if (string.IsNullOrEmpty(rawQuery)) return dict;
            foreach (var part in rawQuery.Split(new[] { '&' }, StringSplitOptions.RemoveEmptyEntries))
            {
                var eq = part.IndexOf('=');
                if (eq < 0) dict[Uri.UnescapeDataString(part)] = "";
                else dict[Uri.UnescapeDataString(part.Substring(0, eq))] = Uri.UnescapeDataString(part.Substring(eq + 1));
            }
            return dict;
        }

        private void HandleClient(TcpClient client)
        {
            using (client)
            {
                NetworkStream stream = null;
                try
                {
                    client.ReceiveTimeout = 5000;
                    client.SendTimeout = 10000;
                    stream = client.GetStream();
                    using var reader = new StreamReader(stream, Encoding.ASCII, false, 4096, true);
                    var reqLine = reader.ReadLine();
                    if (string.IsNullOrWhiteSpace(reqLine)) return;
                    while (!string.IsNullOrEmpty(reader.ReadLine())) { }

                    var parts = reqLine.Split(' ');
                    var rawTarget = parts.Length >= 2 ? parts[1] : "/";
                    var qIdx = rawTarget.IndexOf('?');
                    var path = (qIdx >= 0 ? rawTarget.Substring(0, qIdx) : rawTarget).TrimEnd('/').ToLowerInvariant();
                    if (string.IsNullOrEmpty(path)) path = "/";
                    var qs = ParseQuery(qIdx >= 0 ? rawTarget.Substring(qIdx + 1) : "");

                    switch (path)
                    {
                        case "/health":
                            WriteJson(stream, 200, _runMain(() => NaninovelBridge.GetHealth(), 10000));
                            break;
                        case "/goto":
                        {
                            qs.TryGetValue("script", out var script);
                            qs.TryGetValue("line", out var lineStr);
                            int.TryParse(lineStr ?? "0", out var lineIdx);
                            WriteJson(stream, 200, _runMain(() => NaninovelBridge.Goto(script ?? "", lineIdx), 10000));
                            break;
                        }
                        case "/ctrl":
                        {
                            qs.TryGetValue("action", out var action);
                            WriteJson(stream, 200, _runMain(() => NaninovelBridge.Control((action ?? "").ToLowerInvariant()), 10000));
                            break;
                        }
                        case "/state":
                            WriteJson(stream, 200, _runMain(() => NaninovelBridge.GetState(), 10000));
                            break;
                        case "/uis":
                            WriteJson(stream, 200, _runMain(() => NaninovelBridge.DumpUis(), 10000));
                            break;
                        case "/vars":
                            WriteJson(stream, 200, _runMain(() => NaninovelBridge.DumpVars(), 10000));
                            break;
                        case "/run":
                        {
                            qs.TryGetValue("code", out var code);
                            WriteJson(stream, 200, _runMain(() => NaninovelBridge.RunScriptText(code ?? ""), 10000));
                            break;
                        }
                        case "/shot":
                        {
                            var png = _captureShot(10000);
                            WriteBytes(stream, 200, "image/png", png);
                            break;
                        }
                        default:
                            WriteJson(stream, 404, new { error = "unknown endpoint", path });
                            break;
                    }
                }
                catch (Exception ex)
                {
                    if (stream != null)
                    {
                        try { WriteJson(stream, 500, new { error = ex.Message, type = ex.GetType().Name }); }
                        catch { }
                    }
                }
            }
        }

        private static void WriteBytes(NetworkStream stream, int status, string contentType, byte[] body)
        {
            var reason = status == 200 ? "OK" : (status == 404 ? "Not Found" : "Internal Server Error");
            var header = Encoding.ASCII.GetBytes(
                $"HTTP/1.1 {status} {reason}\r\n" +
                $"Content-Type: {contentType}\r\n" +
                $"Content-Length: {body.Length}\r\n" +
                $"Connection: close\r\n\r\n"
            );
            stream.Write(header, 0, header.Length);
            stream.Write(body, 0, body.Length);
            stream.Flush();
        }

        private static void WriteJson(NetworkStream stream, int status, object payload)
        {
            var bytes = Encoding.UTF8.GetBytes(MiniJson.Serialize(payload));
            WriteBytes(stream, status, "application/json; charset=utf-8", bytes);
        }
    }
}
