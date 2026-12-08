/**
 * The logo's opening animation, played once when the app starts from cold.
 *
 * Android first shows its own still splash: the mark, 120 wide, centred on
 * deep purple (expo-splash-screen in app.json). This draws exactly that
 * picture over the app, then the system splash is hidden underneath it, so
 * nothing jumps. Then:
 *
 *   - a wave runs round the petals, clockwise from the top: each one steps
 *     out a little and back;
 *   - the mark turns slightly and zooms towards you while the purple fades,
 *     opening onto the app, which has been loading behind it all along.
 *
 * About 1.1 seconds in all, and only once the app is ready, so it never adds
 * a wait. With the system's "remove animations" on, the purple just fades.
 * Every move runs on the UI thread (Reanimated).
 */

import { useEffect, useId, useState } from "react";
import { StyleSheet } from "react-native";
import Animated, {
  Easing,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withDelay,
  withSequence,
  withTiming,
  type SharedValue,
} from "react-native-reanimated";
import Svg, { Defs, LinearGradient, Path, Stop } from "react-native-svg";

import { MARK_COLOURS, MARK_GRADIENT, PETAL_PATHS } from "@/lib/brand-mark";
import { colors } from "@/theme/tokens";

/** As the native splash's imageWidth in app.json: change both together. */
export const OPENING_MARK_SIZE = 120;

/** Each petal's middle, from the mark's centre, in the 48-unit grid. */
const PETAL_CENTRES = [
  [3.84, -18.06],
  [16.23, -12.55],
  [18.47, -0.1],
  [14.36, 10.98],
  [1.76, 14.42],
  [-8.6, 9.78],
  [-12.04, -0.66],
  [-7.3, -14.01],
] as const;

const RIPPLE_STEP_MS = 55;
const RIPPLE_OUT_MS = 190;
const RIPPLE_BACK_MS = 230;
const ZOOM_AT_MS = 660;
const ZOOM_MS = 440;
const FADE_AT_MS = 770;
const FADE_MS = 330;
export const OPENING_MS = ZOOM_AT_MS + ZOOM_MS;
const REDUCED_FADE_MS = 300;

const UNIT = OPENING_MARK_SIZE / 48;

function Petal({ index, wave, gradientId }: { index: number; wave: SharedValue<number>; gradientId: string }) {
  const [cx, cy] = PETAL_CENTRES[index];
  const length = Math.hypot(cx, cy) || 1;
  const { x1, y1, x2, y2 } = MARK_GRADIENT;

  // A step out along its own direction, a touch bigger about its own middle.
  const style = useAnimatedStyle(() => {
    const p = wave.get();
    const scale = 1 + 0.12 * p;
    const reach = 2.4 * p;
    return {
      transform: [
        { translateX: ((1 - scale) * cx + (cx / length) * reach) * UNIT },
        { translateY: ((1 - scale) * cy + (cy / length) * reach) * UNIT },
        { scale },
      ],
    };
  });

  return (
    <Animated.View style={[StyleSheet.absoluteFill, style]}>
      <Svg width={OPENING_MARK_SIZE} height={OPENING_MARK_SIZE} viewBox="0 0 48 48">
        <Defs>
          <LinearGradient id={gradientId} x1={x1} y1={y1} x2={x2} y2={y2} gradientUnits="userSpaceOnUse">
            <Stop offset="0" stopColor={MARK_COLOURS.start} />
            <Stop offset="0.5" stopColor={MARK_COLOURS.middle} />
            <Stop offset="1" stopColor={MARK_COLOURS.end} />
          </LinearGradient>
        </Defs>
        <Path d={PETAL_PATHS[index]} fill={`url(#${gradientId})`} />
      </Svg>
    </Animated.View>
  );
}

export function OpeningMark({ onShown, onDone }: { onShown: () => void; onDone: () => void }) {
  const uid = `opening${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const reduced = useReducedMotion();
  const [laidOut, setLaidOut] = useState(false);
  const waves = [
    useSharedValue(0),
    useSharedValue(0),
    useSharedValue(0),
    useSharedValue(0),
    useSharedValue(0),
    useSharedValue(0),
    useSharedValue(0),
    useSharedValue(0),
  ];
  const zoom = useSharedValue(0);
  const cover = useSharedValue(1);

  const coverStyle = useAnimatedStyle(() => ({ opacity: cover.get() }));
  const markStyle = useAnimatedStyle(() => {
    const z = zoom.get();
    return { transform: [{ scale: 1 + 8 * z }, { rotate: `${25 * z}deg` }] };
  });

  useEffect(() => {
    if (!laidOut) return;
    // The same picture is on screen now, so the system's can go.
    onShown();
    if (reduced) {
      cover.set(withTiming(0, { duration: REDUCED_FADE_MS }));
    } else {
      waves.forEach((wave, index) => {
        wave.set(
          withDelay(
            index * RIPPLE_STEP_MS,
            withSequence(
              withTiming(1, { duration: RIPPLE_OUT_MS, easing: Easing.inOut(Easing.ease) }),
              withTiming(0, { duration: RIPPLE_BACK_MS, easing: Easing.inOut(Easing.ease) }),
            ),
          ),
        );
      });
      zoom.set(withDelay(ZOOM_AT_MS, withTiming(1, { duration: ZOOM_MS, easing: Easing.bezier(0.6, 0, 0.4, 1) })));
      cover.set(withDelay(FADE_AT_MS, withTiming(0, { duration: FADE_MS })));
    }
    const timer = setTimeout(onDone, (reduced ? REDUCED_FADE_MS : OPENING_MS) + 50);
    return () => clearTimeout(timer);
    // Once, when first on screen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [laidOut]);

  return (
    <Animated.View
      testID="opening-mark"
      pointerEvents="none"
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      style={[styles.cover, coverStyle]}
      onLayout={() => setLaidOut(true)}
    >
      <Animated.View style={[styles.mark, markStyle]}>
        {PETAL_PATHS.map((d, index) => (
          <Petal key={d} index={index} wave={waves[index]} gradientId={`${uid}-${index}`} />
        ))}
      </Animated.View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  cover: {
    ...StyleSheet.absoluteFill,
    zIndex: 1000,
    elevation: 1000,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.brandDeep,
  },
  mark: { width: OPENING_MARK_SIZE, height: OPENING_MARK_SIZE },
});
