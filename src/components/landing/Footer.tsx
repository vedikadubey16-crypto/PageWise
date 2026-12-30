import { BookOpen } from "lucide-react";

export function Footer({ loginUrl = "/login" }: { loginUrl?: string }) {
  return (
    <footer className="border-t border-[#EFEBF9]/80 bg-white/75 py-10 backdrop-blur-sm">
      <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-6 px-5 sm:flex-row sm:items-center sm:px-8">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-[#7C3AED] to-[#4C1D95] text-white">
            <BookOpen className="h-4 w-4" strokeWidth={2.1} aria-hidden="true" />
          </span>
          <div>
            <p className="font-display text-sm font-bold text-[#14112B]">PageWise</p>
            <p className="text-xs text-[#6D6B85]">AI-Powered PDF Learning Assistant</p>
          </div>
        </div>

        <nav className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm text-[#52516A]" aria-label="Footer navigation">
          <a href="#features" className="transition-colors hover:text-[#6D28D9]">
            Features
          </a>
          <a href="#how-it-works" className="transition-colors hover:text-[#6D28D9]">
            How It Works
          </a>
          <a href="#about" className="transition-colors hover:text-[#6D28D9]">
            About
          </a>
          <a href={loginUrl} className="transition-colors hover:text-[#6D28D9]">
            Login
          </a>
          <a href="/privacy" className="transition-colors hover:text-[#6D28D9]">
            Privacy
          </a>
          <a href="/terms" className="transition-colors hover:text-[#6D28D9]">
            Terms
          </a>
        </nav>
      </div>
    </footer>
  );
}
