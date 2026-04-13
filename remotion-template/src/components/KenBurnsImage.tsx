import React from "react";
import {
  AbsoluteFill,
  Img,
  interpolate,
  useCurrentFrame,
  staticFile,
} from "remotion";
import { VIDEO_CONFIG, KenBurnsDirection } from "../config";

interface KenBurnsImageProps {
  src: string;
  durationInFrames: number;
  direction?: KenBurnsDirection;
  zoomAmount?: number;
  panAmount?: number;
  overlay?: string;
  alt?: string;
  hueShift?: number;
}

export const KenBurnsImage: React.FC<KenBurnsImageProps> = ({
  src,
  durationInFrames,
  direction = "zoom-in",
  zoomAmount,
  panAmount,
  overlay,
  alt = "Bhagavad Gita verse illustration",
  hueShift = 0,
}) => {
  const frame = useCurrentFrame();

  // Cubic ease-in-out: simulates real camera inertia (accelerate, cruise, decelerate)
  const linear = interpolate(frame, [0, durationInFrames], [0, 1], {
    extrapolateRight: "clamp",
  });
  const progress = linear < 0.5
    ? 4 * linear * linear * linear
    : 1 - Math.pow(-2 * linear + 2, 3) / 2;

  const zoom = zoomAmount ?? VIDEO_CONFIG.KEN_BURNS.zoomAmount;
  const pan = panAmount ?? VIDEO_CONFIG.KEN_BURNS.panAmount;

  let transform: string;
  switch (direction) {
    case "zoom-in":
      transform = `scale(${1 + progress * zoom})`;
      break;
    case "zoom-out":
      transform = `scale(${1 + zoom - progress * zoom})`;
      break;
    case "pan-left":
      transform = `scale(${1 + zoom}) translateX(${-progress * pan}%)`;
      break;
    case "pan-right":
      transform = `scale(${1 + zoom}) translateX(${progress * pan}%)`;
      break;
  }

  // Resolve image path: wrap relative paths with staticFile() so they resolve from public/
  const imageSrc = src.startsWith("http") || src.startsWith("/") ? src : staticFile(src);

  // Animated color grading: images warm up subtly over each slide's duration
  const cg = VIDEO_CONFIG.COLOR_GRADE;
  const hueRotate = hueShift !== 0 ? ` hue-rotate(${hueShift}deg)` : "";
  const imageFilter = cg.enabled
    ? `sepia(${interpolate(frame, [0, durationInFrames], [...cg.sepiaRange], { extrapolateRight: "clamp" })}) saturate(${interpolate(frame, [0, durationInFrames], [...cg.saturateRange], { extrapolateRight: "clamp" })}) brightness(${interpolate(frame, [0, durationInFrames], [...cg.brightnessRange], { extrapolateRight: "clamp" })})${hueRotate}`
    : `sepia(0.08) saturate(1.1)${hueRotate}`;

  return (
    <AbsoluteFill>
      <div
        style={{
          width: "100%",
          height: "100%",
          overflow: "hidden",
          position: "relative",
        }}
      >
        <Img
          src={imageSrc}
          alt={alt}
          loading="eager"
          style={{
            width: "100%",
            height: "100%",
            objectFit: "cover",
            transform,
            transformOrigin: "center center",
            filter: imageFilter,
          }}
        />
        {overlay && (
          <div
            style={{
              position: "absolute",
              top: 0,
              left: 0,
              right: 0,
              bottom: 0,
              background: overlay,
            }}
          />
        )}
      </div>
    </AbsoluteFill>
  );
};
