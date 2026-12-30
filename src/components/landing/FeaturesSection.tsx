import {
  FileText,
  GraduationCap,
  ListChecks,
  MessageSquareQuote,
} from "lucide-react";

const FEATURES = [
  {
    icon: FileText,
    title: "AI PDF Summaries",
    description:
      "Turn lengthy PDF documents into structured, easy-to-understand summaries.",
    meta: "Complete, section-wise & key points",
  },
  {
    icon: MessageSquareQuote,
    title: "Chat With Your PDF",
    description:
      "Ask questions and receive answers grounded in the uploaded document, with relevant page references.",
    meta: "Verified context & page citations",
  },
  {
    icon: ListChecks,
    title: "AI-Generated Quizzes",
    description:
      "Test your understanding with quizzes generated from the uploaded PDF.",
    meta: "Quick, topic-wise & practice modes",
  },
  {
    icon: GraduationCap,
    title: "Personalized Learning",
    description:
      "Use quiz performance and learning activity to help students identify knowledge gaps and improve their learning.",
    meta: "Weak-topic diagnostics & review",
  },
];

export function FeaturesSection() {
  return (
    <section id="features" className="bg-white/60 py-20 backdrop-blur-[2px] sm:py-24 lg:py-28">
      <div className="mx-auto max-w-6xl px-5 sm:px-8">
        <div className="reveal-up mx-auto max-w-2xl text-center">
          <p className="text-[11px] font-semibold tracking-[0.16em] text-[#6D28D9] uppercase">
            Capabilities
          </p>
          <h2 className="font-display mt-3 text-3xl font-bold tracking-[-0.03em] text-[#14112B] sm:text-4xl">
            Everything you need to actually master a PDF.
          </h2>
          <p className="mt-4 text-base leading-relaxed text-[#52516A] sm:text-[1.05rem]">
            Every feature works directly from the document you upload, keeping answers,
            summaries, and assessments anchored to the source text.
          </p>
        </div>

        <div className="mt-14 grid gap-5 sm:grid-cols-2 lg:gap-6">
          {FEATURES.map((feature, index) => {
            const Icon = feature.icon;
            return (
              <article
                key={feature.title}
                style={{ transitionDelay: `${index * 70}ms` }}
                className="reveal-up group relative overflow-hidden rounded-2xl border border-[#E7E3F5]/90 bg-white/85 p-7 backdrop-blur-sm transition-all duration-300 hover:-translate-y-0.5 hover:border-[#CFC4F6] hover:shadow-[0_18px_40px_rgba(76,29,149,0.07)]"
              >
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-[#8B5CF6]/40 to-transparent opacity-0 transition-opacity duration-300 group-hover:opacity-100"
                />
                <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-[#E5DEFB] bg-[#F7F5FF] text-[#6D28D9] transition-colors duration-200 group-hover:bg-[#6D28D9] group-hover:text-white">
                  <Icon className="h-5 w-5" strokeWidth={1.9} aria-hidden="true" />
                </div>
                <h3 className="font-display mt-5 text-xl font-semibold tracking-[-0.02em] text-[#14112B]">
                  {feature.title}
                </h3>
                <p className="mt-2.5 text-[0.96rem] leading-[1.68] text-[#52516A]">
                  {feature.description}
                </p>
                <p className="mt-5 inline-flex items-center rounded-full border border-[#EFEBF9] bg-[#FAF9FF] px-3 py-1 text-xs font-medium text-[#5B21B6]">
                  {feature.meta}
                </p>
              </article>
            );
          })}
        </div>
      </div>
    </section>
  );
}
