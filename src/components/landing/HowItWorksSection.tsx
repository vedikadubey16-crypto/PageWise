import { BrainCircuit, CheckCircle2, FileUp } from "lucide-react";

const STEPS = [
  {
    number: "01",
    title: "Upload Your PDF",
    description: "Upload your study material or document.",
    detail: "Text is extracted cleanly page by page and indexed for accurate retrieval.",
    icon: FileUp,
  },
  {
    number: "02",
    title: "Learn With AI",
    description: "Generate summaries and ask questions about the uploaded content.",
    detail: "Explore structured overviews and follow-up Q&A backed by page citations.",
    icon: BrainCircuit,
  },
  {
    number: "03",
    title: "Test Your Knowledge",
    description: "Generate quizzes and evaluate your understanding.",
    detail: "Spot weaker topics quickly and reinforce what matters most.",
    icon: CheckCircle2,
  },
];

export function HowItWorksSection() {
  return (
    <section
      id="how-it-works"
      className="border-y border-[#EFEBF9]/80 bg-[#F7F5FF]/58 py-20 backdrop-blur-[2px] sm:py-24 lg:py-28"
    >
      <div className="mx-auto max-w-6xl px-5 sm:px-8">
        <div className="reveal-up mx-auto max-w-2xl text-center">
          <p className="text-[11px] font-semibold tracking-[0.16em] text-[#6D28D9] uppercase">
            How It Works
          </p>
          <h2 className="font-display mt-3 text-3xl font-bold tracking-[-0.03em] text-[#14112B] sm:text-4xl">
            From static PDF to active comprehension in three steps.
          </h2>
        </div>

        <div className="relative mt-14 grid gap-6 md:grid-cols-3 md:gap-7">
          {/* Subtle connecting hairline on desktop */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-11 right-[16%] left-[16%] hidden h-px bg-gradient-to-r from-[#DDD6FE] via-[#A78BFA]/70 to-[#DDD6FE] md:block"
          />

          {STEPS.map((step, index) => {
            const Icon = step.icon;
            return (
              <div
                key={step.number}
                style={{ transitionDelay: `${index * 90}ms` }}
                className="reveal-up relative rounded-2xl border border-[#E5DEFB]/90 bg-white/88 p-7 shadow-[0_8px_28px_rgba(20,17,43,0.03)] backdrop-blur-sm"
              >
                <div className="flex items-center justify-between">
                  <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-[#DDD6FE] bg-[#F7F5FF] text-[#6D28D9]">
                    <Icon className="h-5 w-5" strokeWidth={1.9} aria-hidden="true" />
                  </span>
                  <span className="font-display text-sm font-bold tracking-[0.14em] text-[#7C3AED]">
                    {step.number}
                  </span>
                </div>

                <h3 className="font-display mt-6 text-lg font-semibold tracking-[-0.02em] text-[#14112B]">
                  {step.number} – {step.title}
                </h3>
                <p className="mt-2 text-[0.96rem] font-medium leading-relaxed text-[#2C2947]">
                  {step.description}
                </p>
                <p className="mt-2 text-sm leading-relaxed text-[#64627D]">
                  {step.detail}
                </p>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
