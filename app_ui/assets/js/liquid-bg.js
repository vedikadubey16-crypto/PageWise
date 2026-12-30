/* Clean WebGL Liquid Glass background for non-dashboard PageWise routes (/login, /verify-otp, /privacy, /terms) */

(function initPageWiseLiquidBg() {
  if (typeof window === "undefined" || typeof document === "undefined") return;

  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const isSmallMobile = window.matchMedia("(max-width: 767px) and (pointer: coarse)").matches;

  const host = document.createElement("div");
  host.setAttribute("aria-hidden", "true");
  host.style.cssText =
    "position:fixed;inset:0;z-index:0;pointer-events:none;overflow:hidden;" +
    "background:radial-gradient(60% 60% at 78% 22%, rgba(196,181,253,0.34), rgba(237,233,254,0.3) 45%, rgba(255,255,255,0) 75%)," +
    "radial-gradient(50% 50% at 18% 82%, rgba(167,139,250,0.22), rgba(255,255,255,0) 72%), #ffffff;";

  document.body.prepend(host);

  if (prefersReducedMotion || isSmallMobile) {
    return;
  }

  const canvas = document.createElement("canvas");
  canvas.style.cssText = "display:block;width:100%;height:100%;";
  host.appendChild(canvas);

  const gl = canvas.getContext("webgl", { alpha: true, antialias: false, powerPreference: "low-power" });
  if (!gl) {
    canvas.remove();
    return;
  }

  const vsSource = `
    attribute vec2 aPos;
    varying vec2 vUv;
    void main() {
      vUv = aPos * 0.5 + 0.5;
      gl_Position = vec4(aPos, 0.0, 1.0);
    }
  `;

  const fsSource = `
    precision mediump float;
    uniform sampler2D uTexture;
    uniform float uTime;
    uniform vec2 uPointer;
    uniform float uPointerStrength;
    uniform vec2 uResolution;
    uniform float uTextureMix;
    varying vec2 vUv;

    float hash(vec2 p) {
      return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123);
    }

    float noise(vec2 p) {
      vec2 i = floor(p);
      vec2 f = fract(p);
      vec2 u = f * f * (3.0 - 2.0 * f);
      return mix(
        mix(hash(i + vec2(0.0, 0.0)), hash(i + vec2(1.0, 0.0)), u.x),
        mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x),
        u.y
      );
    }

    void main() {
      vec2 uv = vUv;
      float aspect = max(uResolution.x / max(uResolution.y, 1.0), 0.5);
      float t = uTime * 0.28;
      float n1 = noise(uv * vec2(3.2 * aspect, 3.2) + vec2(t, -t * 0.6));
      float n2 = noise(uv * vec2(6.0 * aspect, 6.0) - vec2(t * 0.7, t * 0.45));
      vec2 flowOffset = vec2(n1 - 0.5, n2 - 0.5) * 0.024;

      vec2 delta = (uv - uPointer) * vec2(aspect, 1.0);
      float dist = length(delta);
      float rippleWave = sin(dist * 26.0 - uTime * 4.5) * exp(-dist * 5.0);
      vec2 pointerDir = dist > 0.0001 ? normalize(delta) : vec2(0.0);
      vec2 pointerOffset = pointerDir * rippleWave * 0.016 * uPointerStrength;

      vec2 displacedUv = clamp(uv + flowOffset + pointerOffset, 0.002, 0.998);
      vec4 sampled = texture2D(uTexture, displacedUv);

      vec3 daylightBase = vec3(0.986, 0.982, 1.0);
      vec3 baseColor = mix(daylightBase, sampled.rgb, uTextureMix);

      float crest = smoothstep(0.45, 0.88, (n1 + n2) * 0.5) * 0.14;
      float pointerHighlight = exp(-dist * 4.0) * 0.11 * uPointerStrength;
      vec3 lavenderTint = vec3(0.92, 0.89, 1.0);
      vec3 violetTint = vec3(0.67, 0.54, 0.98);

      vec3 finalColor = mix(baseColor, lavenderTint, crest);
      finalColor = mix(finalColor, violetTint, pointerHighlight);
      gl_FragColor = vec4(finalColor, 1.0);
    }
  `;

  function compileShader(type, source) {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      gl.deleteShader(shader);
      return null;
    }
    return shader;
  }

  const vs = compileShader(gl.VERTEX_SHADER, vsSource);
  const fs = compileShader(gl.FRAGMENT_SHADER, fsSource);
  const program = gl.createProgram();
  if (!vs || !fs || !program) {
    canvas.remove();
    return;
  }
  gl.attachShader(program, vs);
  gl.attachShader(program, fs);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    canvas.remove();
    return;
  }
  gl.useProgram(program);

  const quadBuffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, quadBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const aPos = gl.getAttribLocation(program, "aPos");
  gl.enableVertexAttribArray(aPos);
  gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 0, 0);

  // Offscreen clean white/lavender/violet liquid texture (no text or watermarks)
  const off = document.createElement("canvas");
  off.width = 1024;
  off.height = 640;
  const ctx = off.getContext("2d");
  if (!ctx) {
    canvas.remove();
    return;
  }
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, off.width, off.height);

  const g1 = ctx.createRadialGradient(off.width * 0.78, off.height * 0.22, 20, off.width * 0.78, off.height * 0.22, off.width * 0.58);
  g1.addColorStop(0, "rgba(196, 181, 253, 0.52)");
  g1.addColorStop(0.45, "rgba(237, 233, 254, 0.56)");
  g1.addColorStop(1, "rgba(255, 255, 255, 0)");
  ctx.fillStyle = g1;
  ctx.fillRect(0, 0, off.width, off.height);

  const g2 = ctx.createRadialGradient(off.width * 0.56, off.height * 0.52, 10, off.width * 0.56, off.height * 0.52, off.width * 0.42);
  g2.addColorStop(0, "rgba(139, 92, 246, 0.22)");
  g2.addColorStop(0.55, "rgba(221, 214, 254, 0.34)");
  g2.addColorStop(1, "rgba(255, 255, 255, 0)");
  ctx.fillStyle = g2;
  ctx.fillRect(0, 0, off.width, off.height);

  const g3 = ctx.createRadialGradient(off.width * 0.2, off.height * 0.84, 10, off.width * 0.2, off.height * 0.84, off.width * 0.52);
  g3.addColorStop(0, "rgba(167, 139, 250, 0.28)");
  g3.addColorStop(0.5, "rgba(245, 243, 255, 0.48)");
  g3.addColorStop(1, "rgba(255, 255, 255, 0)");
  ctx.fillStyle = g3;
  ctx.fillRect(0, 0, off.width, off.height);

  const tex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, off);

  const uTexture = gl.getUniformLocation(program, "uTexture");
  const uTime = gl.getUniformLocation(program, "uTime");
  const uPointer = gl.getUniformLocation(program, "uPointer");
  const uPointerStrength = gl.getUniformLocation(program, "uPointerStrength");
  const uResolution = gl.getUniformLocation(program, "uResolution");
  const uTextureMix = gl.getUniformLocation(program, "uTextureMix");
  let textureMix = 0.9;

  const waveImg = new Image();
  waveImg.onload = () => {
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, waveImg);
    textureMix = 0.22;
  };
  waveImg.src = "/landing/assets/liquid-texture.webp";

  let targetX = 0.55;
  let targetY = 0.45;
  let curX = 0.55;
  let curY = 0.45;
  let targetStrength = 0;
  let curStrength = 0;

  function syncSize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const w = Math.max(1, window.innerWidth);
    const h = Math.max(1, window.innerHeight);
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform2f(uResolution, w, h);
  }
  syncSize();

  window.addEventListener("resize", syncSize, { passive: true });
  window.addEventListener(
    "pointermove",
    (e) => {
      targetX = e.clientX / Math.max(1, window.innerWidth);
      targetY = 1 - e.clientY / Math.max(1, window.innerHeight);
      targetStrength = 1;
    },
    { passive: true }
  );
  document.addEventListener("mouseleave", () => {
    targetStrength = 0;
  });

  const start = performance.now();
  let rafId = 0;
  function frame(now) {
    if (!document.hidden) {
      curX += (targetX - curX) * 0.08;
      curY += (targetY - curY) * 0.08;
      curStrength += (targetStrength - curStrength) * 0.06;
      gl.uniform1i(uTexture, 0);
      gl.uniform1f(uTime, (now - start) * 0.001);
      gl.uniform2f(uPointer, curX, curY);
      gl.uniform1f(uPointerStrength, curStrength);
      gl.uniform1f(uTextureMix, textureMix);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }
    rafId = window.requestAnimationFrame(frame);
  }
  rafId = window.requestAnimationFrame(frame);

  window.addEventListener("beforeunload", () => {
    window.cancelAnimationFrame(rafId);
  });
})();
