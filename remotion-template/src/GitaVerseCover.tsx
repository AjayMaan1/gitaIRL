import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import { GitaVerseProps } from "./types";
import { getTheme } from "./themes";

/**
 * Cover photo composition — renders as a static image.
 * Layout: hook question as hero text over cinematic image background
 * Dimensions: 1080x1080 (square for Instagram grid)
 *
 * Instagram Explore Strategy:
 * - Image background (hook image) stops scrolling at thumbnail size
 * - Large bold hookQuestion creates curiosity
 * - Minimal branding for cleaner aesthetic
 * - Consistent layout across all covers = professional grid
 */
export const GitaVerseCover: React.FC<GitaVerseProps> = (props) => {
  const theme = getTheme(props.theme);

  const hookText = props.hookQuestion || props.overallSummary || "";
  // Increased font sizes: 64-84px range (was 42-58px)
  const fontSize = hookText.length > 100 ? 64 : hookText.length > 70 ? 72 : 84;

  // Use first image (hook image) as background
  const backgroundImage = props.imageSet && props.imageSet[0]
    ? staticFile(props.imageSet[0])
    : null;

  return (
    <AbsoluteFill
      style={{
        background: backgroundImage ? "transparent" : `linear-gradient(180deg, ${theme.background} 0%, ${theme.primary}44 100%)`,
        justifyContent: "center",
        alignItems: "center",
        padding: "100px 60px",
      }}
    >
      {/* Background image with dark overlay */}
      {backgroundImage && (
        <>
          <Img
            src={backgroundImage}
            style={{
              position: "absolute",
              width: "100%",
              height: "100%",
              objectFit: "cover",
            }}
          />
          {/* Dark overlay for text readability */}
          <div
            style={{
              position: "absolute",
              width: "100%",
              height: "100%",
              background: "rgba(0, 0, 0, 0.6)",
            }}
          />
        </>
      )}
      {/* Center: Hook question — the reason someone taps (Explore grid) */}
      <div
        style={{
          position: "relative",
          zIndex: 1,
          fontFamily: "'Cormorant Garamond', serif",
          fontSize,
          fontWeight: 900, // Increased from 700 for stronger presence
          color: theme.text,
          textAlign: "center",
          lineHeight: 1.3,
          maxWidth: 920,
          textShadow: "0 4px 24px rgba(0, 0, 0, 0.9), 0 2px 8px rgba(0, 0, 0, 0.8)", // Stronger shadow for readability
        }}
      >
        {hookText}
      </div>

      {/* Bottom-left: Verse badge (moved from top) */}
      <div
        style={{
          position: "absolute",
          bottom: 70,
          left: 70,
          zIndex: 1,
          background: `${theme.primary}dd`, // Slightly transparent
          borderRadius: 10,
          padding: "10px 24px",
        }}
      >
        <span
          style={{
            fontFamily: "'Cormorant Garamond', serif",
            fontSize: 32,
            fontWeight: 700,
            color: theme.text,
          }}
        >
          BG {props.verseRef?.unitLabel || `${props.chapter}.${props.verse}`}
        </span>
      </div>

      {/* Bottom-right: Channel handle */}
      <div
        style={{
          position: "absolute",
          bottom: 70,
          right: 70,
          zIndex: 1,
        }}
      >
        <span
          style={{
            fontFamily: "'Inter', sans-serif",
            fontSize: 22,
            fontWeight: 500,
            color: theme.textSecondary,
            opacity: 0.5,
          }}
        >
          @GitaIRL
        </span>
      </div>

      {/* Decorative Om watermark (brand consistency) */}
      <div
        style={{
          position: "absolute",
          top: "50%",
          left: "50%",
          transform: "translate(-50%, -50%)",
          fontSize: 400,
          color: theme.primary,
          opacity: 0.04,
          pointerEvents: "none",
          zIndex: 0, // Behind everything
        }}
      >
        ॐ
      </div>
    </AbsoluteFill>
  );
};
