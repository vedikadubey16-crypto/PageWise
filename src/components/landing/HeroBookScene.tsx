import { Sparkles } from "lucide-react";

export function HeroBookScene() {
  return (
    <div
      className="relative mx-auto w-full max-w-[520px] select-none"
      role="img"
      aria-label="Open book emitting translucent PDF document pages that dissolve into glowing violet particles and converge into an abstract AI knowledge core"
    >
      {/* Subtle framed atmospheric stage */}
      <div className="relative flex aspect-[10/9] w-full items-center justify-center overflow-hidden rounded-[28px] border border-[#E6E0F8]/90 bg-gradient-to-b from-white/80 via-[#F8F6FF]/85 to-[#EFEAFF]/75 p-4 shadow-[0_24px_64px_rgba(76,29,149,0.08)] backdrop-blur-md">
        {/* Soft background halo */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              "radial-gradient(54% 48% at 50% 34%, rgba(139, 92, 246, 0.17), rgba(255, 255, 255, 0) 75%), radial-gradient(66% 36% at 50% 78%, rgba(109, 40, 217, 0.14), rgba(255, 255, 255, 0) 78%)",
          }}
        />

        {/* Abstract AI Convergence Form at top */}
        <div className="pointer-events-none absolute top-[11%] left-1/2 z-20 flex -translate-x-1/2 flex-col items-center">
          <div className="anim-core-pulse relative flex h-16 w-16 items-center justify-center rounded-2xl border border-[#C4B5FD]/80 bg-gradient-to-br from-white via-[#F3EEFF] to-[#DDD6FE] backdrop-blur-md sm:h-[72px] sm:w-[72px]">
            <div className="absolute -inset-3 rounded-3xl border border-[#DDD6FE]/55" />
            <div className="absolute -inset-6 rounded-[26px] border border-[#EDE9FE]/45" />
            <Sparkles className="h-7 w-7 text-[#6D28D9]" strokeWidth={1.8} />
          </div>
          <span className="mt-3 rounded-full border border-[#E2DAFA] bg-white/85 px-2.5 py-0.5 text-[10px] font-semibold tracking-[0.14em] text-[#5B21B6] uppercase shadow-xs backdrop-blur-sm">
            Synthesized Knowledge
          </span>
        </div>

        {/* Converging Glowing Particles rising from book toward the AI core */}
        <div className="pointer-events-none absolute inset-x-0 top-[21%] bottom-[38%] z-10 flex items-center justify-center">
          <div className="relative h-full w-64">
            {[
              { left: "18%", top: "30%", delay: "0s", startX: "-22px", startY: "64px", size: "h-2 w-2" },
              { left: "34%", top: "24%", delay: "0.7s", startX: "-10px", startY: "74px", size: "h-1.5 w-1.5" },
              { left: "50%", top: "18%", delay: "1.4s", startX: "0px", startY: "76px", size: "h-2.5 w-2.5" },
              { left: "66%", top: "24%", delay: "2.1s", startX: "12px", startY: "70px", size: "h-1.5 w-1.5" },
              { left: "80%", top: "32%", delay: "2.8s", startX: "24px", startY: "62px", size: "h-2 w-2" },
              { left: "42%", top: "28%", delay: "3.2s", startX: "-14px", startY: "58px", size: "h-1.5 w-1.5" },
              { left: "58%", top: "28%", delay: "3.8s", startX: "16px", startY: "56px", size: "h-1.5 w-1.5" },
            ].map((p, idx) => (
              <span
                key={idx}
                className={`anim-particle-converge absolute rounded-full bg-gradient-to-tr from-[#6D28D9] to-[#C4B5FD] shadow-[0_0_12px_rgba(124,58,237,0.65)] ${p.size}`}
                style={
                  {
                    left: p.left,
                    top: p.top,
                    animationDelay: p.delay,
                    "--tx-start": p.startX,
                    "--ty-start": p.startY,
                  } as React.CSSProperties
                }
              />
            ))}
          </div>
        </div>

        {/* Floating PDF Document Pages emerging from the open book */}
        <div className="pointer-events-none absolute inset-x-0 top-[34%] z-10 flex items-center justify-center">
          {/* Left rising PDF sheet */}
          <div className="anim-doc-rise-a absolute -translate-x-20 rounded-xl border border-[#DDD6FE] bg-white/95 p-2.5 shadow-[0_10px_28px_rgba(109,40,217,0.12)]">
            <div className="mb-1.5 flex items-center justify-between gap-3">
              <span className="rounded bg-[#EDE9FE] px-1.5 py-0.5 text-[9px] font-bold tracking-wider text-[#5B21B6]">
                PDF
              </span>
              <span className="h-1.5 w-1.5 rounded-full bg-[#A78BFA]" />
            </div>
            <div className="space-y-1">
              <div className="h-1 w-11 rounded-full bg-[#C4B5FD]" />
              <div className="h-1 w-9 rounded-full bg-[#E5E0FA]" />
              <div className="h-1 w-10 rounded-full bg-[#EDE9FE]" />
            </div>
          </div>

          {/* Center rising PDF sheet */}
          <div className="anim-doc-rise-center absolute rounded-xl border border-[#D4C8FA] bg-white/95 p-2.5 shadow-[0_12px_30px_rgba(109,40,217,0.14)]">
            <div className="mb-1.5 flex items-center justify-between gap-3">
              <span className="rounded bg-[#6D28D9] px-1.5 py-0.5 text-[9px] font-bold tracking-wider text-white">
                P. 14
              </span>
              <span className="h-1.5 w-1.5 rounded-full bg-[#7C3AED]" />
            </div>
            <div className="space-y-1">
              <div className="h-1 w-12 rounded-full bg-[#A78BFA]" />
              <div className="h-1 w-8 rounded-full bg-[#DDD6FE]" />
              <div className="h-1 w-11 rounded-full bg-[#EDE9FE]" />
            </div>
          </div>

          {/* Right rising PDF sheet */}
          <div className="anim-doc-rise-b absolute translate-x-20 rounded-xl border border-[#DDD6FE] bg-white/95 p-2.5 shadow-[0_10px_28px_rgba(109,40,217,0.12)]">
            <div className="mb-1.5 flex items-center justify-between gap-3">
              <span className="rounded bg-[#F3EEFF] px-1.5 py-0.5 text-[9px] font-bold tracking-wider text-[#6D28D9]">
                NOTES
              </span>
              <span className="h-1.5 w-1.5 rounded-full bg-[#8B5CF6]" />
            </div>
            <div className="space-y-1">
              <div className="h-1 w-10 rounded-full bg-[#C4B5FD]" />
              <div className="h-1 w-12 rounded-full bg-[#E5E0FA]" />
              <div className="h-1 w-7 rounded-full bg-[#EDE9FE]" />
            </div>
          </div>
        </div>

        {/* Central 3D Architectural Open Book SVG */}
        <svg
          viewBox="0 0 520 260"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          className="relative z-10 mt-auto w-full max-w-[440px]"
        >
          <defs>
            <radialGradient id="bookUnderShadow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="#4C1D95" stopOpacity="0.28" />
              <stop offset="65%" stopColor="#7C3AED" stopOpacity="0.1" />
              <stop offset="100%" stopColor="#7C3AED" stopOpacity="0" />
            </radialGradient>
            <linearGradient id="leftCover" x1="36" y1="184" x2="260" y2="215" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#3B0764" />
              <stop offset="100%" stopColor="#5B21B6" />
            </linearGradient>
            <linearGradient id="rightCover" x1="260" y1="215" x2="484" y2="184" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#5B21B6" />
              <stop offset="100%" stopColor="#3B0764" />
            </linearGradient>
            <linearGradient id="leftPageGrad" x1="62" y1="100" x2="260" y2="195" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#FFFFFF" />
              <stop offset="82%" stopColor="#F5F2FF" />
              <stop offset="100%" stopColor="#E6DEFC" />
            </linearGradient>
            <linearGradient id="rightPageGrad" x1="260" y1="195" x2="458" y2="100" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#E6DEFC" />
              <stop offset="18%" stopColor="#F7F5FF" />
              <stop offset="100%" stopColor="#FFFFFF" />
            </linearGradient>
            <radialGradient id="centerSpineLight" cx="50%" cy="62%" r="54%">
              <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.95" />
              <stop offset="35%" stopColor="#DDD6FE" stopOpacity="0.5" />
              <stop offset="100%" stopColor="#8B5CF6" stopOpacity="0" />
            </radialGradient>
          </defs>

          {/* Soft floor shadow */}
          <ellipse cx="260" cy="224" rx="205" ry="22" fill="url(#bookUnderShadow)" />

          {/* Hardcover base */}
          <path
            d="M42 182L252 214C257 215 263 215 268 214L478 182C484 181 488 186 484 190L268 224C263 225 257 225 252 224L36 190C32 186 36 181 42 182Z"
            fill="url(#leftCover)"
          />
          <path
            d="M260 215L478 182C484 181 488 186 484 190L268 224C264 225 261 225 260 225V215Z"
            fill="url(#rightCover)"
          />

          {/* Layered page stack edges */}
          <path
            d="M52 174L258 205V212L46 181C44 178 48 174 52 174Z"
            fill="#EDE9FE"
            stroke="#D6CCF7"
            strokeWidth="0.8"
          />
          <path
            d="M468 174L262 205V212L474 181C476 178 472 174 468 174Z"
            fill="#EDE9FE"
            stroke="#D6CCF7"
            strokeWidth="0.8"
          />

          {/* Left curved page */}
          <g className="anim-page-float-left" style={{ transformOrigin: "260px 190px" }}>
            <path
              d="M56 168C58 124 72 96 92 84C144 74 206 86 260 120V198C202 178 126 174 56 168Z"
              fill="url(#leftPageGrad)"
              stroke="#DDD6FE"
              strokeWidth="1.2"
            />
            {/* Refined document lines on left page */}
            <path d="M98 106C144 100 194 108 236 126" stroke="#C4B5FD" strokeWidth="2.4" strokeLinecap="round" />
            <path d="M92 122C140 116 192 124 236 140" stroke="#E2DBFB" strokeWidth="2" strokeLinecap="round" />
            <path d="M88 136C136 130 190 138 234 152" stroke="#E2DBFB" strokeWidth="2" strokeLinecap="round" />
            <path d="M84 150C132 145 186 152 232 164" stroke="#EBE6FD" strokeWidth="2" strokeLinecap="round" />
          </g>

          {/* Right curved page */}
          <g className="anim-page-float-right" style={{ transformOrigin: "260px 190px" }}>
            <path
              d="M464 168C462 124 448 96 428 84C376 74 314 86 260 120V198C318 178 394 174 464 168Z"
              fill="url(#rightPageGrad)"
              stroke="#DDD6FE"
              strokeWidth="1.2"
            />
            {/* Refined document lines on right page */}
            <path d="M284 126C326 108 376 100 422 106" stroke="#A78BFA" strokeWidth="2.4" strokeLinecap="round" />
            <path d="M284 140C328 124 380 116 428 122" stroke="#DDD6FE" strokeWidth="2" strokeLinecap="round" />
            <path d="M286 152C330 138 384 130 432 136" stroke="#E2DBFB" strokeWidth="2" strokeLinecap="round" />
            <path d="M288 164C334 152 388 145 436 150" stroke="#EBE6FD" strokeWidth="2" strokeLinecap="round" />
          </g>

          {/* Luminous central spine beam */}
          <ellipse cx="260" cy="148" rx="90" ry="72" fill="url(#centerSpineLight)" />
          <path d="M260 120V200" stroke="#C4B5FD" strokeWidth="1.5" />
        </svg>
      </div>
    </div>
  );
}
