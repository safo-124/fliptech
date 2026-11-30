import Svg, { Defs, G, LinearGradient, Path, RadialGradient, Stop } from "react-native-svg";

import { MARK_COLOURS, MARK_GRADIENT, MARK_HIGHLIGHT, PETAL_PATHS } from "@/lib/brand-mark";

/**
 * The Fliiptech mark, still: the logo's petals in its gradient, as the
 * website's BrandMark draws it. For places where the watching eyes
 * (WatchingMark) would be out of place, such as a certificate.
 */
export function BrandMark({ size = 40 }: { size?: number }) {
  const { x1, y1, x2, y2 } = MARK_GRADIENT;
  const { cx, cy, r, from, opacity } = MARK_HIGHLIGHT;
  return (
    <Svg width={size} height={size} viewBox="0 0 48 48" accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Defs>
        <LinearGradient id="mark-gradient" x1={x1} y1={y1} x2={x2} y2={y2} gradientUnits="userSpaceOnUse">
          <Stop offset="0" stopColor={MARK_COLOURS.start} />
          <Stop offset="0.5" stopColor={MARK_COLOURS.middle} />
          <Stop offset="1" stopColor={MARK_COLOURS.end} />
        </LinearGradient>
        <RadialGradient id="mark-highlight" cx={cx} cy={cy} r={r} gradientUnits="userSpaceOnUse">
          <Stop offset={from} stopColor="#ffffff" stopOpacity={opacity} />
          <Stop offset="1" stopColor="#ffffff" stopOpacity={0} />
        </RadialGradient>
      </Defs>
      <G fill="url(#mark-gradient)">
        {PETAL_PATHS.map((d) => (
          <Path key={d} d={d} />
        ))}
      </G>
      <G fill="url(#mark-highlight)">
        {PETAL_PATHS.map((d) => (
          <Path key={d} d={d} />
        ))}
      </G>
    </Svg>
  );
}
