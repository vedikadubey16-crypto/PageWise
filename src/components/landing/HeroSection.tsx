import { ArrowRight, Check } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FluidType } from "@/components/ui/fluid-type";
import { HeroBookScene } from "@/components/landing/HeroBookScene";

export function HeroSection({ loginUrl = "/login" }: { loginUrl?: string }) {
  return (
    <section className="relative overflow-hidden border-b border-[#EFEBF9]/80 bg-transparent pt-10 pb-20 sm:pt-14 sm:pb-24 lg:pt-20 lg:pb-28">

      {/* Subtle architectural grid hairline overlay */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 z-[1] opacity-[0.35]"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgba(215, 207, 245, 0.35) 1px, transparent 1px), linear-gradient(to bottom, rgba(215, 207, 245, 0.35) 1px, transparent 1px)",
          backgroundSize: "64px 64px",
          maskImage: "radial-gradient(ellipse 80% 70% at 50% 45%, black 35%, transparent 100%)",
          WebkitMaskImage:
            "radial-gradient(ellipse 80% 70% at 50% 45%, black 35%, transparent 100%)",
        }}
      />

      <div className="relative z-10 mx-auto grid max-w-6xl items-center gap-12 px-5 sm:px-8 lg:grid-cols-[1.08fr_0.92fr] lg:gap-10">
        {/* Left: Editorial Copy & Actions */}
        <div className="max-w-xl">
          <Badge className="mb-6">
            <span className="h-1.5 w-1.5 rounded-full bg-[#7C3AED]" aria-hidden="true" />
            <span>AI-POWERED PDF LEARNING ASSISTANT</span>
          </Badge>

          <h1 className="font-display tracking-[-0.035em] text-[#14112B]">
            <FluidType
              as="span"
              minSizeRem={2.35}
              maxSizeRem={3.85}
              vwFactor={4.4}
              interactiveSheen={false}
              className="block leading-[1.08] font-bold"
            >
              Turn Your PDFs Into
            </FluidType>

            <span className="relative mt-1 inline-block">
              <FluidType
                as="span"
                minSizeRem={3.1}
                maxSizeRem={5.15}
                vwFactor={5.8}
                interactiveSheen
                className="font-editorial bg-gradient-to-r from-[#5B21B6] via-[#7C3AED] to-[#4C1D95] bg-clip-text pr-2 leading-[1.02] font-bold text-transparent italic"
              >
                Knowledge
              </FluidType>
              <span className="font-editorial text-[clamp(3.1rem,5.8vw,5.15rem)] leading-[1.02] font-bold text-[#6D28D9] italic">
                .
              </span>
              <svg
                viewBox="0 0 260 14"
                fill="none"
                aria-hidden="true"
                className="mt-1 h-3 w-[88%] max-w-[270px]"
              >
                <path
                  d="M2 10.5C74 2.5 166 2 256 8.5"
                  stroke="url(#pwKnowledgeUnderline)"
                  strokeWidth="2.8"
                  strokeLinecap="round"
                />
                <defs>
                  <linearGradient
                    id="pwKnowledgeUnderline"
                    x1="0"
                    y1="0"
                    x2="260"
                    y2="0"
                    gradientUnits="userSpaceOnUse"
                  >
                    <stop offset="0%" stopColor="#6D28D9" stopOpacity="0.85" />
                    <stop offset="65%" stopColor="#8B5CF6" stopOpacity="0.65" />
                    <stop offset="100%" stopColor="#C4B5FD" stopOpacity="0.15" />
                  </linearGradient>
                </defs>
              </svg>
            </span>
          </h1>

          <p className="mt-6 max-w-lg text-[1.05rem] leading-[1.68] text-[#4C4A66] sm:text-[1.125rem]">
            Your PDFs are more than documents. Transform them into interactive learning
            experiences with AI-powered summaries, document-based conversations and
            personalized quizzes.
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-3.5">
            <Button href={loginUrl} variant="violet" size="lg">
              <span>Start Learning Free</span>
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Button>
            <Button href="#features" variant="outline" size="lg">
              <span>Explore Features</span>
            </Button>
          </div>

          <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-2.5 text-[0.86rem] font-medium text-[#52516A]">
            {[
              "Grounded in your uploaded PDF",
              "Exact page citations",
              "Quizzes & gap tracking",
            ].map((item) => (
              <span key={item} className="inline-flex items-center gap-2">
                <span className="flex h-4 w-4 items-center justify-center rounded-full bg-[#EDE9FE] text-[#6D28D9]">
                  <Check className="h-2.5 w-2.5" strokeWidth={2.75} aria-hidden="true" />
                </span>
                {item}
              </span>
            ))}
          </div>
        </div>

        {/* Right: Open Book Visual Storytelling */}
        <div className="relative">
          <HeroBookScene />
        </div>
      </div>
    </section>
  );
}
