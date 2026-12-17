import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { RotateCcw } from 'lucide-react';
import type { Volume } from './imageMath';

type Mode = 'mip' | 'composite' | 'surface';

interface Preset {
  label: string;
  low: number; // real-world values mapped to 0..1 opacity ramp
  high: number;
  color: [number, number, number];
}

const CT_PRESETS: Preset[] = [
  { label: 'Bone', low: 200, high: 1200, color: [1.0, 0.95, 0.85] },
  { label: 'Soft tissue + bone', low: -200, high: 800, color: [1.0, 0.7, 0.6] },
  { label: 'Skin', low: -500, high: 100, color: [0.95, 0.75, 0.65] },
];

const VERTEX = `#version 300 es
in vec2 aPos;
out vec2 vUv;
void main() { vUv = aPos; gl_Position = vec4(aPos, 0.0, 1.0); }`;

// Ray marching through a unit cube scaled to the physical extent of the volume.
const FRAGMENT = `#version 300 es
precision highp float;
precision highp sampler3D;
uniform sampler3D uVol;
uniform mat3 uRot;
uniform vec3 uExtent;   // physical size, longest axis = 1
uniform int uMode;      // 0 MIP, 1 composite, 2 surface
uniform float uLow;     // 0..1 (already windowed)
uniform float uHigh;
uniform vec3 uColor;
uniform float uAspect;
in vec2 vUv;
out vec4 outColor;

vec2 hitBox(vec3 ro, vec3 rd, vec3 bmin, vec3 bmax) {
  vec3 t0 = (bmin - ro) / rd;
  vec3 t1 = (bmax - ro) / rd;
  vec3 tmin = min(t0, t1);
  vec3 tmax = max(t0, t1);
  return vec2(max(max(tmin.x, tmin.y), tmin.z), min(min(tmax.x, tmax.y), tmax.z));
}

void main() {
  vec3 ro = uRot * vec3(vUv.x * uAspect, vUv.y, 2.5);
  vec3 rd = normalize(uRot * vec3(0.0, 0.0, -1.0));
  vec3 bmax = uExtent * 0.5;
  vec2 t = hitBox(ro, rd, -bmax, bmax);
  if (t.x > t.y) { outColor = vec4(0.0, 0.0, 0.0, 1.0); return; }
  t.x = max(t.x, 0.0);
  float stepSize = 1.0 / 320.0;
  vec4 acc = vec4(0.0);
  float best = 0.0;
  for (int i = 0; i < 1200; i++) {
    float tt = t.x + float(i) * stepSize;
    if (tt > t.y) break;
    vec3 p = ro + rd * tt;
    vec3 uvw = p / uExtent + 0.5;
    float v = texture(uVol, uvw).r;
    if (uMode == 0) {
      best = max(best, v);
    } else {
      float a = clamp((v - uLow) / max(1e-3, uHigh - uLow), 0.0, 1.0);
      if (uMode == 2) {
        if (a > 0.5) {
          // Shade by the local gradient (central differences).
          float d = 1.0 / 128.0;
          vec3 g = vec3(
            texture(uVol, uvw + vec3(d, 0, 0)).r - texture(uVol, uvw - vec3(d, 0, 0)).r,
            texture(uVol, uvw + vec3(0, d, 0)).r - texture(uVol, uvw - vec3(0, d, 0)).r,
            texture(uVol, uvw + vec3(0, 0, d)).r - texture(uVol, uvw - vec3(0, 0, d)).r);
          vec3 n = normalize(-g + 1e-5);
          float light = 0.25 + 0.75 * abs(dot(n, -rd));
          acc = vec4(uColor * light, 1.0);
          break;
        }
      } else {
        a = a * a * 0.08;
        vec3 c = uColor * (0.35 + 0.65 * v);
        acc.rgb += (1.0 - acc.a) * a * c;
        acc.a += (1.0 - acc.a) * a;
        if (acc.a > 0.97) break;
      }
    }
  }
  if (uMode == 0) outColor = vec4(vec3(best), 1.0);
  else outColor = vec4(acc.rgb, 1.0);
}`;

function compile(gl: WebGL2RenderingContext, type: number, source: string): WebGLShader {
  const shader = gl.createShader(type)!;
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    throw new Error(gl.getShaderInfoLog(shader) || 'Shader compile failed');
  }
  return shader;
}

function rotation(yaw: number, pitch: number): Float32Array {
  const cy = Math.cos(yaw);
  const sy = Math.sin(yaw);
  const cp = Math.cos(pitch);
  const sp = Math.sin(pitch);
  // R = Ry(yaw) * Rx(pitch), column-major for WebGL.
  return new Float32Array([cy, 0, -sy, sy * sp, cp, cy * sp, sy * cp, -sp, cy * cp]);
}

/**
 * S1.39 3D view: GPU ray marching of the study volume (WebGL2 3D texture).
 * Modes: maximum-intensity projection, composite rendering with a transfer
 * function, and a shaded iso-surface. Drag to rotate.
 */
export const Volume3D: React.FC<{ volume: Volume }> = ({ volume }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const glState = useRef<{ gl: WebGL2RenderingContext; program: WebGLProgram } | null>(null);
  const [mode, setMode] = useState<Mode>('composite');
  const [presetIndex, setPresetIndex] = useState(0);
  const [angles, setAngles] = useState({ yaw: 0.6, pitch: -0.35 });
  const [error, setError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [uploaded, setUploaded] = useState(0);
  const drag = useRef<{ x: number; y: number; yaw: number; pitch: number } | null>(null);

  const { meta } = volume;
  const isCt = meta.modality === 'CT';
  const presets = useMemo<Preset[]>(
    () =>
      isCt
        ? CT_PRESETS
        : [
            {
              label: 'Bright structures',
              low: meta.display.window_center,
              high: meta.display.window_center + meta.display.window_width / 2,
              color: [1, 0.95, 0.85],
            },
          ],
    [isCt, meta.display.window_center, meta.display.window_width],
  );
  const preset = presets[Math.min(presetIndex, presets.length - 1)];

  // Normalise the volume once to 0..255 over its value range (R8 texture).
  const texture = useMemo(() => {
    const lo = isCt ? -1000 : meta.display.value_min;
    const hi = isCt ? 2000 : meta.display.value_max;
    const span = Math.max(1, hi - lo);
    const out = new Uint8Array(volume.values.length);
    for (let i = 0; i < out.length; i += 1) {
      out[i] = Math.max(0, Math.min(255, ((volume.values[i] - lo) / span) * 255));
    }
    return { data: out, lo, span };
  }, [volume, isCt, meta.display.value_min, meta.display.value_max]);

  // Set up WebGL once the canvas exists (a callback ref, so errors can be shown
  // without setting state inside an effect).
  const attachCanvas = useCallback((canvas: HTMLCanvasElement | null) => {
    canvasRef.current = canvas;
    if (!canvas || glState.current) return;
    const gl = canvas.getContext('webgl2');
    if (!gl) {
      setError('3D rendering needs a browser with WebGL2.');
      return;
    }
    try {
      const program = gl.createProgram()!;
      gl.attachShader(program, compile(gl, gl.VERTEX_SHADER, VERTEX));
      gl.attachShader(program, compile(gl, gl.FRAGMENT_SHADER, FRAGMENT));
      gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error('Program link failed');
      gl.useProgram(program);
      const buffer = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.bufferData(
        gl.ARRAY_BUFFER,
        new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]),
        gl.STATIC_DRAW,
      );
      const loc = gl.getAttribLocation(program, 'aPos');
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      glState.current = { gl, program };
      setReady(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : '3D rendering failed.');
    }
  }, []);

  // Upload the volume as a 3D texture whenever it changes.
  useEffect(() => {
    const state = glState.current;
    if (!state || !ready) return;
    const { gl } = state;
    const { slices, rows, columns } = meta.dimensions;
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_3D, tex);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.texImage3D(
      gl.TEXTURE_3D,
      0,
      gl.R8,
      columns,
      rows,
      slices,
      0,
      gl.RED,
      gl.UNSIGNED_BYTE,
      texture.data,
    );
    gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    for (const wrap of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T, gl.TEXTURE_WRAP_R]) {
      gl.texParameteri(gl.TEXTURE_3D, wrap, gl.CLAMP_TO_EDGE);
    }
    setUploaded((n) => n + 1);
    return () => gl.deleteTexture(tex);
  }, [ready, meta.dimensions, texture]);

  useEffect(() => {
    const state = glState.current;
    const canvas = canvasRef.current;
    if (!state || !canvas) return;
    const { gl, program } = state;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = canvas.clientWidth * dpr;
    canvas.height = canvas.clientHeight * dpr;
    gl.viewport(0, 0, canvas.width, canvas.height);
    const { slices, rows, columns } = meta.dimensions;
    const sp = meta.spacing_mm;
    const ext = [columns * sp.column, rows * sp.row, slices * sp.slice];
    const longest = Math.max(...ext);
    gl.uniform3f(
      gl.getUniformLocation(program, 'uExtent'),
      ext[0] / longest,
      ext[1] / longest,
      ext[2] / longest,
    );
    gl.uniformMatrix3fv(
      gl.getUniformLocation(program, 'uRot'),
      false,
      rotation(angles.yaw, angles.pitch),
    );
    gl.uniform1i(
      gl.getUniformLocation(program, 'uMode'),
      mode === 'mip' ? 0 : mode === 'composite' ? 1 : 2,
    );
    gl.uniform1f(gl.getUniformLocation(program, 'uLow'), (preset.low - texture.lo) / texture.span);
    gl.uniform1f(
      gl.getUniformLocation(program, 'uHigh'),
      (preset.high - texture.lo) / texture.span,
    );
    gl.uniform3fv(gl.getUniformLocation(program, 'uColor'), preset.color);
    gl.uniform1f(gl.getUniformLocation(program, 'uAspect'), canvas.width / canvas.height);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }, [angles, mode, preset, texture, meta.dimensions, meta.spacing_mm, uploaded]);

  if (!meta.is_volume) {
    return (
      <p className="text-xs text-slate-400 p-6">
        3D rendering needs a volumetric study (CT or MR series). This study has a single image.
      </p>
    );
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {(['composite', 'surface', 'mip'] as Mode[]).map((m) => (
          <button
            key={m}
            type="button"
            aria-pressed={mode === m}
            onClick={() => setMode(m)}
            className={`px-2.5 py-1 rounded border ${
              mode === m
                ? 'bg-cyan-600 border-cyan-600 text-white'
                : 'border-slate-600 text-slate-200'
            }`}
          >
            {m === 'mip' ? 'MIP' : m === 'composite' ? 'Volume (composite)' : 'Surface'}
          </button>
        ))}
        {mode !== 'mip' && (
          <select
            aria-label="Transfer function preset"
            value={presetIndex}
            onChange={(e) => setPresetIndex(Number(e.target.value))}
            className="bg-slate-800 text-slate-100 border border-slate-600 rounded px-2 py-1"
          >
            {presets.map((p, i) => (
              <option key={p.label} value={i}>
                {p.label}
              </option>
            ))}
          </select>
        )}
        <button
          type="button"
          onClick={() => setAngles({ yaw: 0.6, pitch: -0.35 })}
          className="flex items-center gap-1 px-2.5 py-1 rounded border border-slate-600 text-slate-200"
        >
          <RotateCcw className="w-3.5 h-3.5" /> Reset view
        </button>
        <span className="text-slate-400">Drag to rotate</span>
      </div>
      <div className="relative h-[420px] bg-black rounded-lg overflow-hidden">
        <canvas
          ref={attachCanvas}
          data-testid="volume-3d-canvas"
          className="absolute inset-0 w-full h-full cursor-move"
          onMouseDown={(e) => {
            drag.current = { x: e.clientX, y: e.clientY, ...angles };
          }}
          onMouseMove={(e) => {
            if (!drag.current) return;
            setAngles({
              yaw: drag.current.yaw + (e.clientX - drag.current.x) * 0.01,
              pitch: Math.max(
                -1.5,
                Math.min(1.5, drag.current.pitch + (e.clientY - drag.current.y) * 0.01),
              ),
            });
          }}
          onMouseUp={() => (drag.current = null)}
          onMouseLeave={() => (drag.current = null)}
        />
        {error && (
          <p
            role="alert"
            className="absolute inset-0 flex items-center justify-center text-xs text-rose-300 p-6 text-center"
          >
            {error}
          </p>
        )}
      </div>
    </div>
  );
};
