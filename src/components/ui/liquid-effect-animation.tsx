"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import * as THREE from "three";
import { cn } from "@/lib/utils";

const DEFAULT_LIQUID_TEXTURE_URL = "/landing/assets/liquid-texture.webp";

export interface LiquidEffectAnimationProps {
  imageUrl?: string;
  text?: string[];
  subText?: string;
  tagline?: string;
  backgroundColor?: string;
  textColor?: string;
  textureOpacity?: number;
  className?: string;
}

const VERTEX_SHADER = `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4(position, 1.0);
  }
`;

const FRAGMENT_SHADER = `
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

    // Gentle liquid silk undulation across the reflective texture
    float t = uTime * 0.28;
    float n1 = noise(uv * vec2(3.2 * aspect, 3.2) + vec2(t, -t * 0.6));
    float n2 = noise(uv * vec2(6.0 * aspect, 6.0) - vec2(t * 0.7, t * 0.45));
    vec2 flowOffset = vec2(n1 - 0.5, n2 - 0.5) * 0.026;

    // Interactive pointer liquid ripple distortion
    vec2 delta = (uv - uPointer) * vec2(aspect, 1.0);
    float dist = length(delta);
    float rippleWave = sin(dist * 26.0 - uTime * 4.5) * exp(-dist * 5.0);
    vec2 pointerDir = dist > 0.0001 ? normalize(delta) : vec2(0.0);
    vec2 pointerOffset = pointerDir * rippleWave * 0.018 * uPointerStrength;

    vec2 displacedUv = clamp(uv + flowOffset + pointerOffset, 0.002, 0.998);
    vec4 sampled = texture2D(uTexture, displacedUv);

    // Keep white/lavender daylight readability while surfacing violet liquid reflections
    vec3 daylightBase = vec3(0.986, 0.982, 1.0);
    float rightBias = smoothstep(0.08, 0.92, uv.x) * 0.65 + 0.35;
    vec3 blended = mix(daylightBase, sampled.rgb, uTextureMix * rightBias);

    // Specular glass-like violet & lavender sheen along liquid crests
    float crest = smoothstep(0.46, 0.88, (n1 + n2) * 0.5) * 0.14;
    float pointerHighlight = exp(-dist * 4.0) * 0.12 * uPointerStrength;
    vec3 lavenderTint = vec3(0.92, 0.89, 1.0);
    vec3 violetTint = vec3(0.67, 0.54, 0.98);

    vec3 finalColor = mix(blended, lavenderTint, crest);
    finalColor = mix(finalColor, violetTint, pointerHighlight);

    gl_FragColor = vec4(finalColor, 1.0);
  }
`;

export function LiquidEffectAnimation({
  imageUrl = DEFAULT_LIQUID_TEXTURE_URL,
  text,
  subText,
  tagline,
  backgroundColor = "#ffffff",
  textColor = "#14112b",
  textureOpacity = 0.24,
  className,
}: LiquidEffectAnimationProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const canvasId = useId();
  const [fallbackActive, setFallbackActive] = useState(false);

  const generateAmbientTexture = useCallback((): HTMLCanvasElement | null => {
    const offscreen = document.createElement("canvas");
    const width = 1024;
    const height = 640;
    offscreen.width = width;
    offscreen.height = height;
    const ctx = offscreen.getContext("2d");
    if (!ctx) return null;

    ctx.fillStyle = backgroundColor;
    ctx.fillRect(0, 0, width, height);

    const glowTopRight = ctx.createRadialGradient(
      width * 0.78,
      height * 0.22,
      20,
      width * 0.78,
      height * 0.22,
      width * 0.58
    );
    glowTopRight.addColorStop(0, "rgba(196, 181, 253, 0.52)");
    glowTopRight.addColorStop(0.45, "rgba(237, 233, 254, 0.56)");
    glowTopRight.addColorStop(1, "rgba(255, 255, 255, 0)");
    ctx.fillStyle = glowTopRight;
    ctx.fillRect(0, 0, width, height);

    const glowMidViolet = ctx.createRadialGradient(
      width * 0.56,
      height * 0.52,
      10,
      width * 0.56,
      height * 0.52,
      width * 0.42
    );
    glowMidViolet.addColorStop(0, "rgba(139, 92, 246, 0.22)");
    glowMidViolet.addColorStop(0.55, "rgba(221, 214, 254, 0.34)");
    glowMidViolet.addColorStop(1, "rgba(255, 255, 255, 0)");
    ctx.fillStyle = glowMidViolet;
    ctx.fillRect(0, 0, width, height);

    const glowBottomLeft = ctx.createRadialGradient(
      width * 0.2,
      height * 0.84,
      10,
      width * 0.2,
      height * 0.84,
      width * 0.52
    );
    glowBottomLeft.addColorStop(0, "rgba(167, 139, 250, 0.28)");
    glowBottomLeft.addColorStop(0.5, "rgba(245, 243, 255, 0.48)");
    glowBottomLeft.addColorStop(1, "rgba(255, 255, 255, 0)");
    ctx.fillStyle = glowBottomLeft;
    ctx.fillRect(0, 0, width, height);

    if (text?.length || subText || tagline) {
      if (subText) {
        ctx.fillStyle = textColor;
        ctx.globalAlpha = 0.22;
        ctx.font = '600 18px "Inter", system-ui, sans-serif';
        ctx.textAlign = "center";
        ctx.fillText(subText.toUpperCase(), width / 2, height * 0.34);
      }
      if (text?.length) {
        ctx.fillStyle = textColor;
        ctx.globalAlpha = 0.12;
        ctx.font = '700 84px "Plus Jakarta Sans", system-ui, sans-serif';
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        text.forEach((line, idx) => {
          ctx.fillText(line, width / 2, height * 0.48 + idx * 92);
        });
      }
      if (tagline) {
        ctx.fillStyle = textColor;
        ctx.globalAlpha = 0.18;
        ctx.font = '500 18px "Inter", system-ui, sans-serif';
        ctx.textAlign = "center";
        ctx.fillText(tagline, width / 2, height * 0.72);
      }
      ctx.globalAlpha = 1;
    }

    return offscreen;
  }, [text, subText, tagline, backgroundColor, textColor]);

  useEffect(() => {
    const container = containerRef.current;
    const canvas = canvasRef.current;
    if (!container || !canvas || typeof window === "undefined") return;

    const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const isSmallMobile = window.matchMedia("(max-width: 767px) and (pointer: coarse)").matches;

    if (prefersReducedMotion || isSmallMobile) {
      setFallbackActive(true);
      return;
    }

    let renderer: THREE.WebGLRenderer | null = null;
    let scene: THREE.Scene | null = null;
    let camera: THREE.OrthographicCamera | null = null;
    let geometry: THREE.PlaneGeometry | null = null;
    let material: THREE.ShaderMaterial | null = null;
    let fallbackTexture: THREE.CanvasTexture | null = null;
    let loadedTexture: THREE.Texture | null = null;
    let rafId = 0;
    let disposed = false;

    const disposeResources = () => {
      geometry?.dispose();
      material?.dispose();
      fallbackTexture?.dispose();
      (loadedTexture as THREE.Texture | null)?.dispose();
      renderer?.dispose();
    };

    const pointerTarget = new THREE.Vector2(0.55, 0.45);
    const pointerCurrent = new THREE.Vector2(0.55, 0.45);
    let targetStrength = 0;
    let currentStrength = 0;

    try {
      const textureCanvas = generateAmbientTexture();
      if (!textureCanvas) {
        setFallbackActive(true);
        return;
      }

      renderer = new THREE.WebGLRenderer({
        canvas,
        alpha: true,
        antialias: false,
        powerPreference: "low-power",
      });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));

      scene = new THREE.Scene();
      camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

      fallbackTexture = new THREE.CanvasTexture(textureCanvas);
      fallbackTexture.minFilter = THREE.LinearFilter;
      fallbackTexture.magFilter = THREE.LinearFilter;
      fallbackTexture.needsUpdate = true;

      geometry = new THREE.PlaneGeometry(2, 2);
      material = new THREE.ShaderMaterial({
        vertexShader: VERTEX_SHADER,
        fragmentShader: FRAGMENT_SHADER,
        uniforms: {
          uTexture: { value: fallbackTexture },
          uTime: { value: 0 },
          uPointer: { value: pointerCurrent },
          uPointerStrength: { value: 0 },
          uResolution: {
            value: new THREE.Vector2(
              container.clientWidth || 1280,
              container.clientHeight || 720
            ),
          },
          uTextureMix: { value: 0.9 },
        },
        depthTest: false,
        depthWrite: false,
      });

      const mesh = new THREE.Mesh(geometry, material);
      scene.add(mesh);

      if (imageUrl) {
        const loader = new THREE.TextureLoader();
        loader.load(
          imageUrl,
          (tex) => {
            if (disposed || !material) {
              tex.dispose();
              return;
            }
            tex.minFilter = THREE.LinearFilter;
            tex.magFilter = THREE.LinearFilter;
            tex.wrapS = THREE.MirroredRepeatWrapping;
            tex.wrapT = THREE.MirroredRepeatWrapping;
            loadedTexture = tex;
            material.uniforms.uTexture.value = tex;
            material.uniforms.uTextureMix.value = Math.max(0.08, Math.min(1, textureOpacity));
            fallbackTexture?.dispose();
            fallbackTexture = null;
          },
          undefined,
          () => {
            // Keep procedural ambient white/lavender texture if asset fails to load
          }
        );
      }

      const syncSize = () => {
        if (disposed || !renderer || !material || !container) return;
        const w = Math.max(1, container.clientWidth);
        const h = Math.max(1, container.clientHeight);
        renderer.setSize(w, h, false);
        material.uniforms.uResolution.value.set(w, h);
      };

      syncSize();

      const resizeObserver =
        "ResizeObserver" in window ? new ResizeObserver(() => syncSize()) : null;
      resizeObserver?.observe(container);
      window.addEventListener("resize", syncSize, { passive: true });

      const onPointerMove = (e: PointerEvent) => {
        const rect = container.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const inside =
          e.clientX >= rect.left &&
          e.clientX <= rect.right &&
          e.clientY >= rect.top &&
          e.clientY <= rect.bottom;
        if (!inside) {
          targetStrength = 0;
          return;
        }
        pointerTarget.set(
          (e.clientX - rect.left) / rect.width,
          1 - (e.clientY - rect.top) / rect.height
        );
        targetStrength = 1;
      };

      const onPointerLeave = () => {
        targetStrength = 0;
      };

      window.addEventListener("pointermove", onPointerMove, { passive: true });
      document.addEventListener("mouseleave", onPointerLeave, { passive: true });

      const clock = new THREE.Clock();
      const renderLoop = () => {
        if (disposed || !renderer || !scene || !camera || !material) return;
        if (!document.hidden) {
          pointerCurrent.lerp(pointerTarget, 0.08);
          currentStrength += (targetStrength - currentStrength) * 0.06;
          material.uniforms.uTime.value = clock.getElapsedTime();
          material.uniforms.uPointerStrength.value = currentStrength;
          renderer.render(scene, camera);
        }
        rafId = window.requestAnimationFrame(renderLoop);
      };
      rafId = window.requestAnimationFrame(renderLoop);

      return () => {
        disposed = true;
        window.cancelAnimationFrame(rafId);
        resizeObserver?.disconnect();
        window.removeEventListener("resize", syncSize);
        window.removeEventListener("pointermove", onPointerMove);
        document.removeEventListener("mouseleave", onPointerLeave);
        disposeResources();
      };
    } catch {
      setFallbackActive(true);
      disposeResources();
    }
  }, [generateAmbientTexture, imageUrl, textureOpacity]);

  return (
    <div
      ref={containerRef}
      aria-hidden="true"
      className={cn(
        "pointer-events-none absolute inset-0 overflow-hidden select-none",
        className
      )}
    >
      {fallbackActive ? (
        <div
          className="h-full w-full"
          style={{
            background:
              "radial-gradient(60% 60% at 78% 22%, rgba(196, 181, 253, 0.35), rgba(237, 233, 254, 0.32) 45%, rgba(255, 255, 255, 0) 75%), radial-gradient(50% 50% at 18% 82%, rgba(167, 139, 250, 0.2), rgba(255, 255, 255, 0) 72%), #ffffff",
          }}
        />
      ) : (
        <canvas
          ref={canvasRef}
          id={`liquid-canvas-${canvasId}`}
          className="block h-full w-full"
        />
      )}
    </div>
  );
}
