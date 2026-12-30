import { BookMarked, Check, FileSearch, Sparkles } from "lucide-react";

const BENEFITS = [
  "Save time understanding lengthy documents.",
  "Get answers directly from your study material.",
  "Revise important concepts.",
  "Evaluate your understanding.",
  "Build better learning habits.",
];

export function WhyPageWiseSection() {
  return (
    <section id="about" className="bg-white/60 py-20 backdrop-blur-[2px] sm:py-24 lg:py-28">
      <div className="mx-auto grid max-w-6xl items-center gap-12 px-5 sm:px-8 lg:grid-cols-2 lg:gap-16">
        {/* Left: Architectural PDF-to-Active-Learning Visual */}
        <div className="reveal-up relative">
          <div className="relative overflow-hidden rounded-3xl border border-[#E5DEFB] bg-gradient-to-br from-[#FAF9FF] via-white to-[#F3EEFF] p-6 shadow-[0_20px_50px_rgba(76,29,149,0.06)] sm:p-8">
            <div className="flex items-center justify-between border-b border-[#ECE7FA] pb-4">
              <div className="flex items-center gap-2.5">
                <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#EDE9FE] text-[#6D28D9]">
                  <FileSearch className="h-4 w-4" aria-hidden="true" />
                </span>
                <div>
                  <p className="text-xs font-semibold text-[#14112B]">Source PDF Document</p>
                  <p className="text-[11px] text-[#6D6B85]">Passive text transformed into active study flow</p>
                </div>
              </div>
              <span className="rounded-full border border-[#DDD6FE] bg-white px-2.5 py-0.5 text-[11px] font-medium text-[#5B21B6]">
                Page-Grounded
              </span>
            </div>

            <div className="mt-5 space-y-4">
              {/* Document Passage Layer */}
              <div className="rounded-2xl border border-[#ECE7FA] bg-white p-4">
                <div className="flex items-center justify-between text-[11px] font-medium text-[#76748F]">
                  <span>Document Passage</span>
                  <span className="text-[#6D28D9]">Page 4</span>
                </div>
                <div className="mt-2.5 space-y-2">
                  <div className="h-2 w-full rounded-full bg-[#EFEBF9]" />
                  <div className="h-2 w-11/12 rounded-full bg-[#F4F1FC]" />
                  <div className="h-2 w-4/5 rounded-full bg-[#E5DEFB]" />
                </div>
              </div>

              {/* Active Synthesis Layer */}
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-2xl border border-[#DDD6FE] bg-white p-4 shadow-[0_6px_18px_rgba(109,40,217,0.05)]">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-[#5B21B6]">
                    <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Structured Summary</span>
                  </div>
                  <p className="mt-2 text-xs leading-relaxed text-[#52516A]">
                    Key mechanism distilled into clear revision notes with source page tags.
                  </p>
                </div>

                <div className="rounded-2xl border border-[#DDD6FE] bg-[#F7F5FF] p-4">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-[#14112B]">
                    <BookMarked className="h-3.5 w-3.5 text-[#6D28D9]" aria-hidden="true" />
                    <span>Active Recall Check</span>
                  </div>
                  <p className="mt-2 text-xs leading-relaxed text-[#52516A]">
                    Instant document quiz verifies comprehension before moving forward.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Right: Narrative + 5 Concrete Benefits */}
        <div className="reveal-up" style={{ transitionDelay: "80ms" }}>
          <p className="text-[11px] font-semibold tracking-[0.16em] text-[#6D28D9] uppercase">
            Why PageWise
          </p>
          <h2 className="font-display mt-3 text-3xl font-bold tracking-[-0.03em] text-[#14112B] sm:text-4xl">
            Stop skimming pages. Start learning from them.
          </h2>
          <p className="mt-4 text-base leading-[1.7] text-[#52516A]">
            Reading a dense PDF cover to cover rarely sticks. PageWise bridges the gap
            between passive reading and active mastery by letting you synthesize, question,
            and test yourself inside one focused workspace.
          </p>

          <ul className="mt-7 space-y-3.5">
            {BENEFITS.map((benefit) => (
              <li key={benefit} className="flex items-start gap-3">
                <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#EDE9FE] text-[#6D28D9]">
                  <Check className="h-3 w-3" strokeWidth={2.75} aria-hidden="true" />
                </span>
                <span className="text-[0.98rem] font-medium text-[#221E42]">{benefit}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
