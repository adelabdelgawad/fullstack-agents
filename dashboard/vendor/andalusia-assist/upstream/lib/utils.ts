import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// Mirrors the @theme tokens in app/globals.css so text-ui, rounded-control etc. merge as their utility group.
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: ["caption", "ui", "prompt", "message", "title", "greeting"],
      radius: ["control", "bubble", "composer", "card"],
      shadow: ["popover"],
    },
  },
});

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
