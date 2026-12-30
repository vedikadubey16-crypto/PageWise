import { Suspense, lazy, useEffect, useState } from "react";
import { FeaturesSection } from "@/components/landing/FeaturesSection";
import { FinalCtaSection } from "@/components/landing/FinalCtaSection";
import { Footer } from "@/components/landing/Footer";
import { HeroSection } from "@/components/landing/HeroSection";
import { HowItWorksSection } from "@/components/landing/HowItWorksSection";
import { Navbar } from "@/components/landing/Navbar";
import { WhyPageWiseSection } from "@/components/landing/WhyPageWiseSection";
import { useScrollReveal } from "@/hooks/useScrollReveal";

const LazyLiquidEffectAnimation = lazy(() =>
  import("@/components/ui/liquid-effect-animation").then((mod) => ({
    default: mod.LiquidEffectAnimation,
  }))
);

export function App() {
  const [loginUrl, setLoginUrl] = useState("/login");
  useScrollReveal();

  useEffect(() => {
    let active = true;
    fetch("/api/public-config")
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && data && typeof data.app_url === "string" && data.app_url.trim()) {
          setLoginUrl(data.app_url.trim());
        }
      })
      .catch(() => {
        // Keep /login default gracefully when static preview is offline
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="relative min-h-screen bg-white text-[#14112B]">
      {/* Fixed full-page Three.js Liquid Glass Canvas behind entire landing page */}
      <Suspense fallback={null}>
        <LazyLiquidEffectAnimation
          backgroundColor="#ffffff"
          textColor="#14112b"
          className="fixed inset-0 z-0 opacity-95"
        />
      </Suspense>

      <div className="relative z-10">
        <Navbar loginUrl={loginUrl} />
        <main>
          <HeroSection loginUrl={loginUrl} />
          <FeaturesSection />
          <HowItWorksSection />
          <WhyPageWiseSection />
          <FinalCtaSection loginUrl={loginUrl} />
        </main>
        <Footer loginUrl={loginUrl} />
      </div>
    </div>
  );
}

export default App;
