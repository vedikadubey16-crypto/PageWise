import { ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/button";

export function FinalCtaSection({ loginUrl = "/login" }: { loginUrl?: string }) {
  return (
    <section className="bg-white/45 py-16 backdrop-blur-[2px] sm:py-20 lg:py-24">
      <div className="mx-auto max-w-6xl px-5 sm:px-8">
        <div
          className="reveal-up relative overflow-hidden rounded-[28px] border border-[#DDD6FE] px-6 py-14 text-center shadow-[0_22px_60px_rgba(109,40,217,0.08)] sm:px-12 sm:py-18"
          style={{
            background:
              "radial-gradient(75% 85% at 15% 15%, rgba(221, 214, 254, 0.55), rgba(255, 255, 255, 0) 65%), radial-gradient(70% 80% at 88% 85%, rgba(196, 181, 253, 0.45), rgba(247, 245, 255, 0.85) 70%), #FAF9FF",
          }}
        >
          <div className="relative z-10 mx-auto max-w-2xl">
            <h2 className="font-display text-3xl font-bold tracking-[-0.03em] text-[#14112B] sm:text-4xl lg:text-[2.65rem] lg:leading-[1.14]">
              Your Next Chapter of Learning Starts Here.
            </h2>
            <p className="mx-auto mt-4 max-w-lg text-base leading-relaxed text-[#4C4A66] sm:text-[1.06rem]">
              Turn the documents you already have into knowledge you can actually use.
            </p>
            <div className="mt-8 flex justify-center">
              <Button href={loginUrl} variant="violet" size="lg">
                <span>Start Learning Free</span>
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
