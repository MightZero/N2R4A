## Event-Driven Scene Engine — GL2 Shader Transitions & Morphing
##
## Implements Naninovel's shader-based transitions natively on Ren'Py 8.6.2 GL2:
##   - Single-texture shader `nani.fx_warp` (uses ONLY `tex0`, so it never fails with `tex1` errors)
##   - Ripple, Swirl, BandedSwirl, SwirlGrid, Wave, Water, RadialWiggle
##   - Pixelate, RadialBlur, Saturate
##   - CircleReveal, CircleStretch, RandomCircleReveal, LineReveal, Waterfall, CloudReveal, SlideIn, DropFade, FadeIn
##
## All custom Transition / Transform callbacks are top-level picklable classes
## with class-level default attributes for Save/Load compatibility.

init -1 python:
    import math as _ns_math

    # Single-texture GL2 shader (`tex0` only) compatible with both Transform(function=...)
    # and custom Displayable renders.
    renpy.register_shader("nani.fx_warp", variables="""
        uniform sampler2D tex0;
        uniform float u_nani_progress;
        uniform float u_nani_mode;
        uniform float u_nani_strength;
        uniform float u_nani_alpha;
        attribute vec2 a_tex_coord;
        varying vec2 v_tex_coord;
    """, vertex_300="""
        v_tex_coord = a_tex_coord;
    """, fragment_300="""
        vec2 uv = v_tex_coord;
        float p = clamp(u_nani_progress, 0.0, 1.0);
        float env = sin(p * 3.14159265);
        vec2 c = uv - vec2(0.5, 0.5);
        float dist = length(c);
        vec2 sample_uv = uv;
        int mode = int(u_nani_mode + 0.5);

        if (mode == 1) {
            // Ripple / Water / RadialWiggle
            float wave = sin(dist * 34.0 - p * 18.0) * 0.022 * env * u_nani_strength;
            vec2 dir = dist > 0.0001 ? (c / dist) : vec2(0.0, 0.0);
            sample_uv = uv + dir * wave;
        } else if (mode == 2) {
            // Swirl / BandedSwirl / SwirlGrid
            float angle = (1.0 - smoothstep(0.0, 0.72, dist)) * env * 2.6 * u_nani_strength;
            float s = sin(angle);
            float co = cos(angle);
            vec2 rc = vec2(c.x * co - c.y * s, c.x * s + c.y * co);
            sample_uv = rc + vec2(0.5, 0.5);
        } else if (mode == 3) {
            // Wave
            float wx = sin(uv.y * 22.0 + p * 12.0) * 0.028 * env * u_nani_strength;
            float wy = cos(uv.x * 16.0 - p * 10.0) * 0.012 * env * u_nani_strength;
            sample_uv = uv + vec2(wx, wy);
        } else if (mode == 4) {
            // Pixelate
            float blocks = mix(192.0, 20.0, env);
            vec2 grid = vec2(blocks, max(10.0, blocks * 0.5625));
            sample_uv = (floor(uv * grid) + 0.5) / grid;
        } else if (mode == 5) {
            // RadialBlur — 12-tap smooth streak
            float rad = 0.036 * env * u_nani_strength;
            vec4 b = vec4(0.0);
            for (int i = 0; i < 12; i++) {
                float k = (float(i) / 11.0) * rad;
                b += texture2D(tex0, clamp(uv - c * k, vec2(0.0), vec2(1.0)));
            }
            vec4 out_b = b / 12.0;
            out_b *= u_nani_alpha;
            gl_FragColor = out_b;
            return;
        } else if (mode == 6) {
            // CircleStretch / CircleReveal — radial stretch outward from center; settles cleanly to 0 at end
            float r = mix(0.0, 0.85, p);
            float ring = smoothstep(r - 0.18, r + 0.08, dist);
            vec2 dir = dist > 0.0001 ? (c / dist) : vec2(0.0, 0.0);
            float pull = r * 0.45 * env * u_nani_strength;
            sample_uv = mix(vec2(0.5, 0.5) + dir * max(0.0, dist - pull), uv, ring);
        }

        vec4 col = texture2D(tex0, clamp(sample_uv, vec2(0.0), vec2(1.0)));

        if (mode == 9) {
            // Saturate pulse
            float luma = dot(col.rgb, vec3(0.299, 0.587, 0.114));
            float sat = 1.0 + 1.35 * env * u_nani_strength;
            col.rgb = clamp(mix(vec3(luma), col.rgb, sat), 0.0, 1.0);
        }

        // Ren'Py GL2 uses premultiplied alpha: scale all four channels.
        col *= u_nani_alpha;
        gl_FragColor = col;
    """)

    _NANI_TRANS_MODES = {
        "ripple": 1.0,
        "water": 1.0,
        "radialwiggle": 1.0,
        "swirl": 2.0,
        "swirlgrid": 2.0,
        "bandedswirl": 2.0,
        "wave": 3.0,
        "pixelate": 4.0,
        "radialblur": 5.0,
        "circlereveal": 6.0,
        "circlestretch": 6.0,
        "randomcirclereveal": 6.0,
        "cloudreveal": 6.0,
        "linereveal": 7.0,
        "waterfall": 7.0,
        "dropfade": 7.0,
        "slidein": 8.0,
        "saturate": 9.0,
    }

    def nani_transition_mode(name):
        if not name:
            return 0.0
        key = str(name).strip().lower()
        return _NANI_TRANS_MODES.get(key, 0.0)

    def nani_make_transition(name, dur=0.5):
        """Build a Ren'Py Transition matching a Naninovel Transition name."""
        d = max(0.05, float(dur or 0.0))
        key = str(name or "").strip().lower()
        if key in ("", "crossfade", "dissolve", "fadein"):
            return Dissolve(d)
        if key in ("circlereveal", "circlestretch", "randomcirclereveal"):
            return IrisTransition(d) if hasattr(store, "IrisTransition") else Dissolve(d)
        if key == "slidein":
            return SlideTransition(d, slide="right") if hasattr(store, "SlideTransition") else Dissolve(d)
        if key in ("waterfall", "linereveal", "dropfade"):
            return CropMove(d, mode="wipedown") if hasattr(store, "CropMove") else Dissolve(d)
        if key == "pixelate":
            return Pixellate(d, 5) if hasattr(store, "Pixellate") else Dissolve(d)
        return Dissolve(d)

    class _NaniShaderWarpFunc(object):
        """Top-level picklable per-frame single-texture shader warp callback."""
        mode = 1.0
        dur = 3.0
        loop = False
        strength = 1.0
        fade_in = False

        def __init__(self, mode=1.0, dur=3.0, loop=False, strength=1.0, fade_in=False):
            self.mode = float(mode)
            self.dur = max(0.08, float(dur))
            self.loop = bool(loop)
            self.strength = float(strength)
            self.fade_in = bool(fade_in)

        def __call__(self, trans, st, at):
            if self.loop:
                p = (st % self.dur) / self.dur
            else:
                p = min(1.0, max(0.0, st / self.dur))
            trans.shader = "nani.fx_warp"
            trans.u_nani_progress = p
            trans.u_nani_mode = self.mode
            trans.u_nani_strength = self.strength
            trans.u_nani_alpha = p if (self.fade_in and not self.loop) else 1.0
            if not self.loop and st >= self.dur:
                trans.u_nani_strength = 0.0
                trans.u_nani_alpha = 1.0
                return None
            return 0.016

    class _NaniShaderCycleDisplayable(renpy.Displayable):
        """Cycles 2+ frames continuously using single-texture GLSL warps + alpha crossfade.

        Matches Naninovel `AnimateActor(Appearance='1|2', Transition='Ripple|Swirl', Duration='25|25')`
        without requiring multi-texture `tex1` binding.
        """
        frames = ()
        modes = (1.0,)
        durs = (25.0,)
        loop = True
        strength = 1.0
        same_pairs = ()

        def __init__(self, frames, modes, durs, loop=True, strength=1.0, same_pairs=(), **properties):
            super(_NaniShaderCycleDisplayable, self).__init__(**properties)
            self.frames = tuple(renpy.easy.displayable(f) for f in frames)
            self.modes = tuple(float(m) for m in (modes or (0.0,)))
            self.durs = tuple(max(0.08, float(d)) for d in (durs or (1.0,)))
            self.loop = bool(loop)
            self.strength = float(strength)
            self.same_pairs = tuple(bool(x) for x in (same_pairs or ()))

        def visit(self):
            return list(self.frames)

        def render(self, width, height, st, at):
            n = len(self.frames)
            if n == 0:
                return renpy.Render(0, 0)
            if n == 1:
                return renpy.render(self.frames[0], width, height, st, at)

            total = sum(self.durs[i % len(self.durs)] for i in range(n))
            t = (st % total) if self.loop else min(st, total - 0.0001)
            acc = 0.0
            idx = 0
            local_p = 0.0
            for i in range(n):
                d = self.durs[i % len(self.durs)]
                if t < acc + d or i == n - 1:
                    idx = i
                    local_p = max(0.0, min(1.0, (t - acc) / d))
                    break
                acc += d

            nxt = (idx + 1) % n
            mode = self.modes[idx % len(self.modes)]

            r0 = renpy.render(self.frames[idx], width, height, st, at)
            rw, rh = r0.width, r0.height
            is_same = (idx < len(self.same_pairs) and self.same_pairs[idx])
            if is_same:
                # Identical frames: single opaque pass prevents 0.75 alpha-dip flicker.
                w0 = renpy.Render(rw, rh)
                w0.add_shader("nani.fx_warp")
                w0.add_uniform("u_nani_progress", local_p)
                w0.add_uniform("u_nani_mode", mode)
                w0.add_uniform("u_nani_strength", self.strength)
                w0.add_uniform("u_nani_alpha", 1.0)
                w0.blit(r0, (0, 0))
                if self.loop or st < total:
                    renpy.redraw(self, 0.033)
                return w0

            r1 = renpy.render(self.frames[nxt], width, height, st, at)
            rw = max(rw, r1.width)
            rh = max(rh, r1.height)

            # Wrap each frame in its own single-texture `nani.fx_warp` Render with smooth alpha blend.
            w0 = renpy.Render(rw, rh)
            w0.add_shader("nani.fx_warp")
            w0.add_uniform("u_nani_progress", local_p)
            w0.add_uniform("u_nani_mode", mode)
            w0.add_uniform("u_nani_strength", self.strength)
            w0.add_uniform("u_nani_alpha", 1.0 - local_p)
            w0.blit(r0, (0, 0))

            w1 = renpy.Render(rw, rh)
            w1.add_shader("nani.fx_warp")
            w1.add_uniform("u_nani_progress", local_p)
            w1.add_uniform("u_nani_mode", mode)
            w1.add_uniform("u_nani_strength", self.strength)
            w1.add_uniform("u_nani_alpha", local_p)
            w1.blit(r1, (0, 0))

            rv = renpy.Render(rw, rh)
            rv.blit(w0, (0, 0))
            rv.blit(w1, (0, 0))
            if self.loop or st < total:
                renpy.redraw(self, 0.033)
            return rv

    class _NaniFadeOutFunc(object):
        """Top-level picklable non-blocking fade-out callback for HideActors Duration > 0."""
        dur = 0.5
        start_alpha = 1.0

        def __init__(self, dur=0.5, start_alpha=1.0):
            self.dur = max(0.05, float(dur))
            self.start_alpha = float(start_alpha)

        def __call__(self, trans, st, at):
            u = min(1.0, max(0.0, st / self.dur))
            trans.alpha = self.start_alpha * (1.0 - u)
            if u >= 1.0:
                trans.alpha = 0.0
                return None
            return 0.016
