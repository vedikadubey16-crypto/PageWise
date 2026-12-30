import { useEffect, useState } from "react";
import { ArrowRight, BookOpen, Menu, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const NAV_LINKS = [
  { label: "Features", href: "#features" },
  { label: "How It Works", href: "#how-it-works" },
  { label: "About", href: "#about" },
];

export function Navbar({ loginUrl = "/login" }: { loginUrl?: string }) {
  const [scrolled, setScrolled] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 16);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    const onResize = () => {
      if (window.innerWidth >= 768) {
        setMobileOpen(false);
      }
    };
    window.addEventListener("resize", onResize, { passive: true });
    return () => window.removeEventListener("resize", onResize);
  }, []);

  return (
    <header
      className={cn(
        "sticky top-0 z-50 w-full transition-all duration-300",
        scrolled
          ? "border-b border-[#E7E3F5]/90 bg-white/85 backdrop-blur-md shadow-[0_6px_28px_rgba(20,17,43,0.04)]"
          : "border-b border-transparent bg-transparent"
      )}
    >
      <div className="mx-auto flex h-[72px] max-w-6xl items-center justify-between px-5 sm:px-8">
        <a
          href="/"
          className="inline-flex items-center gap-2.5 text-[#14112B] transition-opacity hover:opacity-90"
          aria-label="PageWise Home"
        >
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#7C3AED] to-[#4C1D95] text-white shadow-[0_4px_14px_rgba(109,40,217,0.28)]">
            <BookOpen className="h-[18px] w-[18px]" strokeWidth={2.1} aria-hidden="true" />
          </span>
          <span className="font-display text-[1.15rem] font-bold tracking-[-0.025em]">
            PageWise
          </span>
        </a>

        <nav className="hidden items-center gap-1 md:flex" aria-label="Primary navigation">
          {NAV_LINKS.map((item) => (
            <a
              key={item.href}
              href={item.href}
              className="rounded-lg px-3.5 py-2 text-[0.92rem] font-medium text-[#474560] transition-colors hover:bg-[#F5F2FF] hover:text-[#5B21B6]"
            >
              {item.label}
            </a>
          ))}
        </nav>

        <div className="hidden items-center gap-2.5 md:flex">
          <Button href={loginUrl} variant="ghost" size="sm">
            Login
          </Button>
          <Button href={loginUrl} variant="violet" size="sm">
            <span>Start Learning Free</span>
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Button>
        </div>

        <button
          type="button"
          onClick={() => setMobileOpen((prev) => !prev)}
          aria-expanded={mobileOpen}
          aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
          className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-[#E7E3F5] bg-white/80 text-[#14112B] backdrop-blur-sm transition-colors hover:bg-[#F7F5FF] md:hidden"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {mobileOpen && (
        <div className="border-t border-[#E7E3F5] bg-white/95 px-5 py-4 backdrop-blur-md md:hidden">
          <nav className="flex flex-col gap-1" aria-label="Mobile navigation">
            {NAV_LINKS.map((item) => (
              <a
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className="rounded-lg px-3 py-2.5 text-sm font-medium text-[#373550] hover:bg-[#F5F2FF] hover:text-[#5B21B6]"
              >
                {item.label}
              </a>
            ))}
          </nav>
          <div className="mt-3 grid grid-cols-2 gap-2.5 border-t border-[#EFEBF9] pt-3">
            <Button href={loginUrl} variant="outline" size="sm" className="w-full">
              Login
            </Button>
            <Button href={loginUrl} variant="violet" size="sm" className="w-full">
              Start Learning Free
            </Button>
          </div>
        </div>
      )}
    </header>
  );
}
