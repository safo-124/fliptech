import { Star } from "lucide-react-native";
import { View } from "react-native";

import { colors } from "@/theme/tokens";

/** Five stars, filled to the nearest whole one. */
export function Stars({ value, size = 16 }: { value: number; size?: number }) {
  return (
    <View
      style={{ flexDirection: "row", gap: 1 }}
      accessible
      accessibilityLabel={`${value} out of 5 stars`}
    >
      {[1, 2, 3, 4, 5].map((n) => (
        <Star
          key={n}
          size={size}
          color={n <= Math.round(value) ? colors.warn : colors.border}
          fill={n <= Math.round(value) ? colors.warn : "transparent"}
        />
      ))}
    </View>
  );
}
