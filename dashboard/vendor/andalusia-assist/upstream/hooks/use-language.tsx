"use client";

import { DirectionProvider } from "@base-ui/react/direction-provider";
import { createContext, useContext, useEffect, useMemo, type ReactNode } from "react";
import { dictionaryFor, directionOf, type Dictionary, type Language } from "@/lib/i18n/dictionary";

const LanguageContext = createContext<{ language: Language; t: Dictionary; dir: "ltr" | "rtl" }>({
  language: "en", t: dictionaryFor("en"), dir: "ltr",
});

type LanguageScope = { synchronize: () => void; claim: () => () => void };
const ScopeContext = createContext<LanguageScope | null>(null);

function languageScope(language: Language): LanguageScope {
  let children = 0;
  const synchronize = () => {
    if (children > 0) return;
    const html = document.documentElement;
    const dir = directionOf(language);
    if (html.lang !== language) html.lang = language;
    if (html.dir !== dir) html.dir = dir;
  };
  return {
    synchronize,
    claim: () => {
      children += 1;
      return () => {
        children -= 1;
        synchronize();
      };
    },
  };
}

export function useLanguage() {
  return useContext(LanguageContext);
}

export function LanguageProvider({ language, children }: { language: Language; children: ReactNode }) {
  const dir = directionOf(language);
  const parent = useContext(ScopeContext);
  const scope = useMemo(() => languageScope(language), [language]);
  useEffect(() => {
    const release = parent?.claim();
    scope.synchronize();
    return release;
  }, [parent, scope]);
  return (
    <ScopeContext.Provider value={scope}>
      <LanguageContext.Provider value={{ language, t: dictionaryFor(language), dir }}>
        <DirectionProvider direction={dir}>{children}</DirectionProvider>
      </LanguageContext.Provider>
    </ScopeContext.Provider>
  );
}
