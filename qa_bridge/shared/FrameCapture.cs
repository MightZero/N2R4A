using System;
using System.Linq;
using UnityEngine;

namespace N2R4A.QABridge
{
    internal static class FrameCapture
    {
        internal static bool HasPixels(Texture2D texture)
        {
            for (int y = 1; y < 8; y++)
                for (int x = 1; x < 8; x++)
                    if (texture.GetPixel(texture.width*x/8, texture.height*y/8).a > 0.001f)
                        return true;
            return false;
        }

        internal static void RenderCameras(Texture2D image)
        {
            // A hidden player can have a discarded swapchain. Only render screen cameras.
            var cameras = Camera.allCameras.Where(c => c != null && c.enabled && c.targetTexture == null)
                .OrderBy(c => c.depth).ToArray();
            if (cameras.Length == 0) throw new InvalidOperationException("No active display cameras");
            var old = RenderTexture.active;
            var target = RenderTexture.GetTemporary(image.width, image.height, 24);
            try
            {
                RenderTexture.active = target;
                GL.Clear(true, true, Color.clear);
                foreach (var camera in cameras)
                {
                    try
                    {
                        camera.targetTexture = target;
                        camera.Render();
                    }
                    finally { camera.targetTexture = null; }
                }
                RenderTexture.active = target;
                image.ReadPixels(new Rect(0, 0, image.width, image.height), 0, 0);
                image.Apply();
                if (!HasPixels(image)) throw new InvalidOperationException("Screen and camera renders were transparent");
                Debug.Log("N2R4A: camera fallback used; screen overlay UI may be absent.");
            }
            finally
            {
                RenderTexture.active = old;
                RenderTexture.ReleaseTemporary(target);
            }
        }
    }
}
