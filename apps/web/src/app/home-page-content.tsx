"use client";

import React from "react";
import { HomeCta } from "@/components/marketing/home-cta";
import { HomeFaq } from "@/components/marketing/home-faq";
import { HomeFeatures } from "@/components/marketing/home-features";
import { HomeFit } from "@/components/marketing/home-fit";
import { HomeHero } from "@/components/marketing/home-hero";
import { HomeNav } from "@/components/marketing/home-nav";
import { HomePricing } from "@/components/marketing/home-pricing";
import { HomeScenarios } from "@/components/marketing/home-scenarios";

export function HomePageContent() {
  return (
    <div className="flex-1 bg-white">
      <HomeNav />
      <main>
        <HomeHero />
        <HomeScenarios />
        <HomeFeatures />
        <HomeFit />
        <HomePricing />
        <HomeFaq />
        <HomeCta />
      </main>
    </div>
  );
}
