import { ThemeColors, ThemeName } from "./types";

export const THEMES: Record<ThemeName, ThemeColors> = {
  saffron: {
    primary: "#E8740C",
    secondary: "#F5A623",
    accent: "#FFD700",
    background: "#1A0A00",
    overlay: "rgba(26, 10, 0, 0.72)",
    text: "#FFFFFF",
    textSecondary: "#F5D5B0",
    sanskritColor: "#FFD700",
  },
  gold: {
    primary: "#DAA520",
    secondary: "#FFD700",
    accent: "#FFF8DC",
    background: "#1A1500",
    overlay: "rgba(26, 21, 0, 0.72)",
    text: "#FFFFFF",
    textSecondary: "#FFF5D0",
    sanskritColor: "#FFD700",
  },
  blue: {
    primary: "#1E3A8A",
    secondary: "#3B82F6",
    accent: "#93C5FD",
    background: "#0A0A2A",
    overlay: "rgba(10, 10, 42, 0.72)",
    text: "#FFFFFF",
    textSecondary: "#BAD4FF",
    sanskritColor: "#93C5FD",
  },
  teal: {
    primary: "#0D7377",
    secondary: "#14B8A6",
    accent: "#5EEAD4",
    background: "#001A1A",
    overlay: "rgba(0, 26, 26, 0.72)",
    text: "#FFFFFF",
    textSecondary: "#B0E8E0",
    sanskritColor: "#5EEAD4",
  },
  purple: {
    primary: "#5B21B6",
    secondary: "#8B5CF6",
    accent: "#C4B5FD",
    background: "#0F0520",
    overlay: "rgba(15, 5, 32, 0.72)",
    text: "#FFFFFF",
    textSecondary: "#D5C5FF",
    sanskritColor: "#C4B5FD",
  },
  crimson: {
    primary: "#991B1B",
    secondary: "#DC2626",
    accent: "#FCA5A5",
    background: "#1A0505",
    overlay: "rgba(26, 5, 5, 0.72)",
    text: "#FFFFFF",
    textSecondary: "#FFD0D0",
    sanskritColor: "#FCA5A5",
  },
};

export function getTheme(name: ThemeName): ThemeColors {
  return THEMES[name] || THEMES.saffron;
}
