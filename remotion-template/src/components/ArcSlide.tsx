import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { StructuralArc, ThemeColors } from "../types";

interface ArcSlideProps {
  arc: StructuralArc;
  theme: ThemeColors;
}

export const ArcSlide: React.FC<ArcSlideProps> = ({ arc, theme }) => {
  const frame = useCurrentFrame();
  const { movements } = arc;

  // Title fade in
  const titleOpacity = interpolate(frame, [0, 15], [0, 1], {
    extrapolateRight: "clamp",
  });

  // Stagger each movement's appearance
  const framesPerMovement = 45; // ~1.5s per movement at 30fps

  return (
    <AbsoluteFill
      style={{
        justifyContent: "center",
        alignItems: "center",
        padding: "80px 60px 420px 60px",
      }}
    >
      {/* Title */}
      <div
        style={{
          opacity: titleOpacity,
          fontFamily: "'Inter', sans-serif",
          fontSize: 36,
          fontWeight: 700,
          letterSpacing: 4,
          color: theme.accent,
          textTransform: "uppercase",
          marginBottom: 40,
        }}
      >
        THE ARC
      </div>

      {/* Movements */}
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 24,
          maxWidth: 860,
          width: "100%",
        }}
      >
        {movements.map((movement, i) => {
          const moveStart = 20 + i * framesPerMovement;
          const moveOpacity = interpolate(
            frame,
            [moveStart, moveStart + 15],
            [0, 1],
            { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
          );
          const moveX = interpolate(
            frame,
            [moveStart, moveStart + 15],
            [30, 0],
            { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
          );

          return (
            <div
              key={i}
              style={{
                opacity: moveOpacity,
                transform: `translateX(${moveX}px)`,
                display: "flex",
                alignItems: "flex-start",
                gap: 16,
              }}
            >
              {/* Label badge */}
              <div
                style={{
                  flexShrink: 0,
                  background: theme.primary,
                  borderRadius: 8,
                  padding: "6px 14px",
                }}
              >
                <span
                  style={{
                    fontFamily: "'Inter', sans-serif",
                    fontSize: 22,
                    fontWeight: 700,
                    color: theme.text,
                    textTransform: "uppercase",
                    letterSpacing: 1,
                  }}
                >
                  {movement.label}
                </span>
              </div>

              {/* Description */}
              <div
                style={{
                  fontFamily: "'Cormorant Garamond', serif",
                  fontSize: 40,
                  color: theme.text,
                  lineHeight: 1.3,
                }}
              >
                {movement.text}
              </div>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
